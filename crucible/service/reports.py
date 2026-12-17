"""Generic Jinja report rendering with atomic fact-checked publication."""

from __future__ import annotations

import json
import re
from importlib import resources
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from crucible.config import load_raw_yaml
from crucible.runner import validate_run_id
from crucible.security import PathContainmentError, resolve_contained_path
from crucible.service import ServiceContext, ServiceError
from crucible.service.analysis import analysis_lock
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
        except (KeyError, IndexError, StopIteration, ValueError, TypeError, AttributeError):
            expected = None
            status = "mismatch"
        rows.append({**claim, "value": claim["value"], "expected": expected, "status": status})
    return rows


# Optional study-authored caveats, kept next to study.yaml but outside its frozen schema.
STUDY_CAVEATS_FILENAME = "limitations.md"
_STUDY_CAVEATS_MAX_BYTES = 64 * 1024
# ``{{fact:/json/pointer}}`` or ``{{fact:/json/pointer|.2f}}``: a value read from summary.json
# and recorded in the fact check like any template fact. Only simple numeric specs are allowed.
_CAVEAT_FACT = re.compile(r"\{\{\s*fact:(/[^\s{}|]+)(?:\|(,?(?:\.[0-9]{1,2})?[fd%]))?\s*\}\}")
_NUMBER = re.compile(r"(?<![A-Za-z0-9,.])(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?")


def read_study_caveats(study_dir: Path) -> str | None:
    """Return the study's optional caveats Markdown, or None when the study has none.

    The file is plain Markdown, never a Jinja template: it is read as data, must be a
    regular UTF-8 file inside the study folder (no symlinks) and is size-capped.
    """
    candidate = study_dir / STUDY_CAVEATS_FILENAME
    if not candidate.exists() and not candidate.is_symlink():
        return None
    if candidate.is_symlink():
        raise ServiceError("Study caveats file must not be a symlink", status_code=422)
    try:
        path = resolve_contained_path(study_dir, STUDY_CAVEATS_FILENAME)
    except PathContainmentError as exc:
        raise ServiceError("Invalid study caveats path", status_code=403) from exc
    if not path.is_file():
        raise ServiceError("Study caveats path is not a regular file", status_code=422)
    if path.stat().st_size > _STUDY_CAVEATS_MAX_BYTES:
        raise ServiceError("Study caveats file is too large", status_code=422)
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ServiceError("Study caveats file is not valid UTF-8", status_code=422) from exc


def _render_caveats(
    source: str,
    summary: dict[str, Any],
    fact: Any,
    text: Any,
    sentinel: str,
) -> tuple[str, list[str]]:
    """Render caveat Markdown: pointer tokens become checked facts, the rest stays prose.

    Returns the rendered block and the literal numbers written by the study author, which
    the fact check lists as study-authored rather than silently passing them.
    """
    source = source.replace(sentinel[0], "").strip()
    parts: list[str] = []
    authored: list[str] = []
    pos = 0

    def literal(chunk: str) -> None:
        if "{{" in chunk and "fact:" in chunk:
            raise ServiceError("Malformed {{fact:...}} token in study caveats", status_code=422)
        authored.extend(_NUMBER.findall(chunk))
        if chunk:
            parts.append(text(chunk))

    for match in _CAVEAT_FACT.finditer(source):
        literal(source[pos : match.start()])
        pointer, spec = match.group(1), match.group(2)
        try:
            value = _pointer(summary, pointer)
        except (KeyError, IndexError, StopIteration, ValueError, TypeError, AttributeError):
            value = None  # recorded below; the fact check then reports a mismatch
        display: str | None = None
        if spec and value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ServiceError(
                    f"Study caveat format {spec!r} needs a numeric value at {pointer}",
                    status_code=422,
                )
            try:
                display = format(value, spec)
            except ValueError as exc:
                raise ServiceError(
                    f"Study caveat format {spec!r} does not fit the value at {pointer}",
                    status_code=422,
                ) from exc
        parts.append(fact(f"Study caveat {pointer}", pointer, value, display))
        pos = match.end()
    literal(source[pos:])
    return "".join(parts), authored


def _table_cell(value: Any) -> str:
    """Display form of a fact-check value inside one Markdown table cell.

    Only the rendered table changes: newlines become ``<br>`` and pipes are escaped so a
    multi-line value (such as the surprises block) stays inside its row. The fact check
    itself compares the original JSON value, never this display string.
    """
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    return text.replace("|", "\\|").replace("\n", "<br>")


def generate_report(
    ctx: ServiceContext,
    study: str,
    *,
    template: str = "summary",
    run_id: str | None = None,
    ack_wording: bool = False,
) -> dict[str, Any]:
    selected = next((item for item in _TEMPLATES if item["id"] == template), None)
    if selected is None:
        raise ServiceError(f"Unknown report template {template!r}", status_code=422)
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
    with analysis_lock(ctx, study_dir.name, exclusive=False):
        return _generate_report(
            ctx, study, template=template, run_id=run_id, ack_wording=ack_wording
        )


def _generate_report(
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

    def fact(claim: str, pointer: str, value: Any, display: str | None = None) -> Any:
        claims.append({"claim": claim, "source": pointer, "value": value})
        # Fact values are checked by pointer; do not scan digits inside their
        # rendered representation as separate prose claims (for example, a
        # numeric task id in the fact-checked surprises block). ``display`` only
        # changes how the checked value is shown (for example, rounded).
        shown = value if display is None else display
        return f"{prose_sentinel}{shown}{prose_sentinel}"

    prose_sentinel = "\x1eSTUDY_PROSE\x1e"

    def text(value: Any) -> str:
        return f"{prose_sentinel}{value}{prose_sentinel}"

    env = Environment(
        loader=FileSystemLoader(_template_dir(ctx)), undefined=StrictUndefined, autoescape=False
    )
    env.filters["text"] = text

    caveats_source = read_study_caveats(study_dir)
    authored_numbers: list[str] = []

    def study_caveats() -> str:
        # Rendered only where a template asks for it, so its facts land in that
        # template's fact check and nowhere else.
        if caveats_source is None:
            return ""
        rendered, numbers = _render_caveats(caveats_source, summary, fact, text, prose_sentinel)
        authored_numbers.extend(numbers)
        return rendered

    def render(name: str) -> str:
        return env.get_template(f"{name}.md.j2").render(
            study=study_yaml,
            summary=summary,
            analysis=summary,
            fact=fact,
            include_file=include_file,
            text=text,
            study_caveats=study_caveats,
        )

    def include_file(identifier: str) -> str:
        if identifier in {"leaderboard", "limitations", "hypotheses"}:
            return render(identifier)
        return ""

    raw_content = render(template)
    content = raw_content.replace(prose_sentinel, "")
    facts = _fact_rows(summary, claims)
    if authored_numbers:
        facts.append(
            {
                "claim": "Study-authored caveat numbers (not in summary.json)",
                "source": f"studies/{study_dir.name}/{STUDY_CAVEATS_FILENAME}",
                "value": ", ".join(dict.fromkeys(authored_numbers)),
                "status": "authored",
            }
        )
    prose_stripped = re.sub(
        re.escape(prose_sentinel) + r".*?" + re.escape(prose_sentinel), "", raw_content, flags=re.S
    )
    if wording_terms.search(content):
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
    from analysis._io import atomic_write_text

    atomic_write_text(out_path, content if content.endswith("\n") else content + "\n")
    fact_path = out_path.parent / "fact_check.md"
    existing = fact_path.read_text(encoding="utf-8") if fact_path.exists() else "# Fact Check\n"
    section = "| Claim | Source | Value | Status |\n|---|---|---:|---|\n"
    section += (
        "\n".join(
            f"| {_table_cell(row['claim'])} | `{_table_cell(row['source'])}` | "
            f"{_table_cell(row['value'])} | {_table_cell(row['status'])} |"
            for row in facts
        )
        + "\n"
    )
    sections = re.split(r"(?m)^## ([^\n]+)\n", existing)
    section_map = {
        sections[index]: sections[index + 1].strip()
        for index in range(1, len(sections) - 1, 2)
        if sections[index] != template
    }
    section_map[template] = section.strip()
    fact_content = (
        "# Fact Check\n\n"
        + "\n\n".join(f"## {item}\n\n{section_map[item]}" for item in sorted(section_map))
        + "\n"
    )
    atomic_write_text(fact_path, fact_content)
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
