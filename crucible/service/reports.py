"""Generic Jinja report rendering with atomic fact-checked publication."""

from __future__ import annotations

import json
import re
from importlib import resources
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from crucible.config import load_raw_yaml
from crucible.runner import atomic_write_text, validate_run_id
from crucible.security import PathContainmentError, resolve_contained_path
from crucible.service import ServiceContext, ServiceError
from crucible.service.studies import _resolve_study_dir

_TEMPLATES = (
    {"id": "summary", "name": "Study Summary (Markdown)", "filename": "summary.md"},
    {"id": "leaderboard", "name": "Leaderboard (Markdown)", "filename": "leaderboard.md"},
    {"id": "hypotheses", "name": "Hypotheses (Markdown)", "filename": "hypotheses.md"},
    {"id": "limitations", "name": "Limitations (Markdown)", "filename": "limitations.md"},
    {"id": "blog", "name": "Generic Blog (Markdown)", "filename": "blog.md"},
)


def list_templates() -> list[dict[str, str]]:
    return [dict(item) for item in _TEMPLATES]


def _template_dir(ctx: ServiceContext) -> Path:
    local = ctx.root_dir / "report" / "templates"
    if local.is_dir():
        return local
    packaged = resources.files("crucible").joinpath("_report_templates")
    if packaged.is_dir():
        return Path(str(packaged))
    return Path(__file__).resolve().parents[2] / "report" / "templates"


def _pointer(summary: dict[str, Any], pointer: str) -> Any:
    current: Any = summary
    for part in pointer.strip("/").split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(current, list):
            if part.isdigit():
                current = current[int(part)]
            else:
                current = next(
                    item for item in current if item.get("label", item.get("id")) == part
                )
        else:
            current = current[part]
    return current


def _fact_rows(
    summary: dict[str, Any], claims: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    claims = claims or []
    rows: list[dict[str, Any]] = []
    for claim in claims:
        try:
            expected = _pointer(summary, claim["source"])
            status = "match" if expected == claim["value"] else "mismatch"
        except (KeyError, IndexError, StopIteration, ValueError):
            expected = None
            status = "mismatch"
        rows.append({**claim, "value": claim["value"], "expected": expected, "status": status})
    return rows


def generate_report(
    ctx: ServiceContext,
    study: str,
    *,
    template: str = "summary",
    run_id: str | None = None,
    ack_wording: bool = False,
) -> dict[str, Any]:
    """Render a selected generic template only after analysis and fact checks pass."""
    selected = next((item for item in _TEMPLATES if item["id"] == template), None)
    if selected is None:
        raise ServiceError(f"Unknown report template {template!r}", status_code=422)
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
    if run_id is not None:
        try:
            effective_run = validate_run_id(run_id)
        except ValueError as exc:
            raise ServiceError(str(exc), status_code=422) from exc
    else:
        effective_run = "latest"
    try:
        analysis_dir = resolve_contained_path(
            ctx.resolved_results_dir(), f"{study_dir.name}/analysis"
        )
    except PathContainmentError as exc:
        raise ServiceError("Invalid analysis path", status_code=403) from exc
    summary_path = analysis_dir / "summary.json"
    if not summary_path.is_file():
        raise ServiceError("Analysis summary is incomplete", status_code=409)
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ServiceError("Analysis summary is incomplete", status_code=409) from exc
    required = {
        "study",
        "run_id",
        "stub",
        "total_results",
        "leaderboard",
        "comparisons",
        "hypotheses",
        "charts",
    }
    if not isinstance(summary, dict) or not required <= set(summary) or summary.get("stub"):
        raise ServiceError("Analysis summary is incomplete", status_code=409)
    if run_id is not None and summary.get("run_id") != effective_run:
        raise ServiceError(
            "Requested run_id does not match persisted analysis; re-analyse with --run-id",
            status_code=409,
        )
    _, study_yaml = load_raw_yaml(study_dir / "study.yaml")
    claims: list[dict[str, Any]] = []
    wording_terms = re.compile(r"\b(better|wins|outperforms|faster)\b", re.I)

    def fact(claim: str, pointer: str, value: Any) -> Any:
        claims.append({"claim": claim, "source": pointer, "value": value})
        return value

    def text(value: Any) -> str:
        return f'<span data-study-prose="true">{value}</span>'

    def claim_higher(index: int, winner: str) -> str:
        comparisons = summary.get("comparisons", [])
        if not isinstance(index, int) or index < 0 or index >= len(comparisons):
            return ""
        item = comparisons[index]
        winner_side = "a" if item.get("a") == winner else "b" if item.get("b") == winner else ""
        ci = item.get("ci") or [None, None]
        valid = (
            item.get("p_holm") is not None
            and item.get("p_holm") < 0.05
            and ci[0] is not None
            and ci[1] is not None
            and ((winner_side == "a" and ci[0] > 0) or (winner_side == "b" and ci[1] < 0))
        )
        if item.get("fairness", {}).get("comparable") is False:
            valid = False
        if not valid:
            return winner
        claims.append(
            {"claim": f"{winner} is higher", "source": f"/comparisons/{index}/ci", "value": ci}
        )
        return winner

    env = Environment(
        loader=FileSystemLoader(_template_dir(ctx)), undefined=StrictUndefined, autoescape=False
    )
    env.filters["text"] = text

    def include_file(identifier: str) -> str:
        if identifier in {"leaderboard", "limitations", "hypotheses"}:
            return env.get_template(f"{identifier}.md.j2").render(
                study=study_yaml,
                summary=summary,
                analysis=summary,
                fact=fact,
                include_file=include_file,
                text=text,
                claim_higher=claim_higher,
            )
        return ""

    template_obj = env.get_template(f"{template}.md.j2")

    raw_content = template_obj.render(
        study=study_yaml,
        summary=summary,
        analysis=summary,
        fact=fact,
        include_file=include_file,
        text=text,
        claim_higher=claim_higher,
    )
    content = re.sub(r'<span data-study-prose="true">(.*?)</span>', r"\1", raw_content, flags=re.S)
    facts = _fact_rows(summary, claims)
    prose_stripped = re.sub(
        r'<span data-study-prose="true">.*?</span>', "", raw_content, flags=re.S
    )
    if wording_terms.search(content) and not any("is higher" in row["claim"] for row in claims):
        facts.append(
            {"claim": "Comparative wording", "source": "", "value": "", "status": "wording"}
        )

    def numeric_values(value: Any) -> set[str]:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return {str(value)}
        if isinstance(value, dict):
            return set().union(*(numeric_values(item) for item in value.values()))
        if isinstance(value, list):
            return set().union(*(numeric_values(item) for item in value))
        return set()

    tracked_numbers = numeric_values(summary)
    untracked = [
        token
        for token in re.findall(r"(?<![A-Za-z])[0-9]+(?:\.[0-9]+)?", prose_stripped)
        if token not in tracked_numbers and token not in {"0", "1", "95"}
    ]
    if untracked:
        facts.append(
            {
                "claim": "Untracked numeric claim",
                "source": "",
                "value": untracked[0],
                "status": "mismatch",
            }
        )
    if any(row["status"] == "mismatch" for row in facts):
        raise ServiceError("Report blocked: fact_check mismatch", status_code=409)
    if any(row["status"] == "wording" for row in facts) and not ack_wording:
        raise ServiceError("Report blocked: unacknowledged wording issue", status_code=409)
    try:
        out_path = resolve_contained_path(
            ctx.resolved_reports_dir(), f"{study_dir.name}/{effective_run}/{selected['filename']}"
        )
    except PathContainmentError as exc:
        raise ServiceError("Invalid report output path", status_code=403) from exc
    atomic_write_text(out_path, content if content.endswith("\n") else content + "\n")
    fact_path = out_path.parent / "fact_check.md"
    existing = fact_path.read_text(encoding="utf-8") if fact_path.exists() else "# Fact Check\n"
    section = f"\n## {template}\n\n| Claim | Source | Value | Status |\n|---|---|---:|---|\n"
    section += (
        "\n".join(
            f"| {row['claim']} | `{row['source']}` | {row['value']} | {row['status']} |"
            for row in facts
        )
        + "\n"
    )
    atomic_write_text(fact_path, existing.rstrip() + "\n" + section)
    return {
        "study": study_dir.name,
        "run_id": effective_run,
        "file": f"{effective_run}/{selected['filename']}",
        "path": str(out_path),
        "fact_check": facts,
        "content": content,
    }


def get_report(ctx: ServiceContext, study: str, file_rel: str) -> str:
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
    root = ctx.resolved_reports_dir() / study_dir.name
    if not root.exists():
        raise ServiceError(f"No reports found for study {study_dir.name!r}", status_code=404)
    try:
        target = resolve_contained_path(root, file_rel)
    except PathContainmentError as exc:
        raise ServiceError("Invalid report path", status_code=403) from exc
    if not target.is_file():
        raise ServiceError("Report file not found", status_code=404)
    return target.read_text(encoding="utf-8")
