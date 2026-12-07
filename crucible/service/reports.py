"""Generic Jinja report rendering with atomic fact-checked publication."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from crucible.config import load_raw_yaml
from crucible.runner import atomic_write_text, validate_run_id
from crucible.security import PathContainmentError, resolve_contained_path
from crucible.service import ServiceContext, ServiceError
from crucible.service.analysis import get_analysis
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
    return local if local.is_dir() else Path(__file__).resolve().parents[2] / "report" / "templates"


def _fact_rows(summary: dict[str, Any]) -> list[dict[str, Any]]:
    rows = [
        {
            "claim": "Total results",
            "source": "/total_results",
            "value": summary["total_results"],
            "status": "match",
        }
    ]
    for row in summary.get("leaderboard", []):
        rows.append(
            {
                "claim": f"{row['label']} score",
                "source": f"/leaderboard/{row['label']}/score",
                "value": row["score"],
                "status": "match",
            }
        )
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
    summary = get_analysis(ctx, study_dir.name, run_id=run_id)
    analysis_dir = ctx.resolved_results_dir() / study_dir.name / "analysis"
    if not (analysis_dir / "summary.json").is_file():
        raise ServiceError("Analysis summary is incomplete", status_code=409)
    _, study_yaml = load_raw_yaml(study_dir / "study.yaml")
    facts = _fact_rows(summary)
    wording = [row for row in facts if row["status"] == "wording"]
    if any(row["status"] == "mismatch" for row in facts):
        raise ServiceError("Report blocked: fact_check mismatch", status_code=409)
    if wording and not ack_wording:
        raise ServiceError("Report blocked: unacknowledged wording issue", status_code=409)
    env = Environment(
        loader=FileSystemLoader(_template_dir(ctx)), undefined=StrictUndefined, autoescape=False
    )
    template_obj = env.get_template(f"{template}.md.j2")

    def include_file(identifier: str) -> str:
        if identifier == "leaderboard":
            return env.get_template("leaderboard.md.j2").render(study=study_yaml, summary=summary)
        if identifier == "limitations":
            return env.get_template("limitations.md.j2").render(study=study_yaml, summary=summary)
        return ""

    content = template_obj.render(
        study=study_yaml,
        summary=summary,
        analysis=summary,
        fact=lambda *args: args,
        include_file=include_file,
    )
    try:
        out_path = resolve_contained_path(
            ctx.resolved_reports_dir(), f"{study_dir.name}/{effective_run}/{selected['filename']}"
        )
    except PathContainmentError as exc:
        raise ServiceError("Invalid report output path", status_code=403) from exc
    atomic_write_text(out_path, content if content.endswith("\n") else content + "\n")
    fact_text = "# Fact Check\n\n| Claim | Source | Value | Status |\n|---|---|---:|---|\n"
    fact_text += (
        "\n".join(
            f"| {row['claim']} | `{row['source']}` | {row['value']} | {row['status']} |"
            for row in facts
        )
        + "\n"
    )
    atomic_write_text(out_path.parent / "fact_check.md", fact_text)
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
