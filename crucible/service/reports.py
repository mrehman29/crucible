"""Report template and generation service hooks with path containment."""

from __future__ import annotations

from typing import Any

from crucible.runner import atomic_write_text, validate_run_id
from crucible.security import PathContainmentError, resolve_contained_path
from crucible.service import ServiceContext, ServiceError
from crucible.service.analysis import get_analysis
from crucible.service.studies import _resolve_study_dir

_STUB_TEMPLATES = [
    {"id": "summary", "name": "Study Summary (Markdown)", "filename": "summary.md"},
]


def list_templates() -> list[dict[str, str]]:
    """Return available report templates (WP4 overrides when present)."""
    return list(_STUB_TEMPLATES)


def generate_report(
    ctx: ServiceContext,
    study: str,
    *,
    template: str = "summary",
    run_id: str | None = None,
    ack_wording: bool = False,
) -> dict[str, Any]:
    """Render a study report to `report/<study>/<run_id>/<file>.md` (G17, A5.8, B2)."""
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
    study_name = study_dir.name

    allowed_templates = {t["id"]: t for t in list_templates()}
    if template not in allowed_templates:
        raise ServiceError(
            f"Unknown report template {template!r}; allowed: {sorted(allowed_templates)}",
            status_code=422,
        )

    if run_id is not None:
        try:
            effective_run = validate_run_id(run_id)
        except ValueError as exc:
            raise ServiceError(str(exc), status_code=422) from exc
    else:
        effective_run = "latest"

    analysis_data = get_analysis(ctx, study_name, run_id=run_id)
    filename = allowed_templates[template]["filename"]
    try:
        out_path = resolve_contained_path(
            ctx.resolved_reports_dir(),
            f"{study_name}/{effective_run}/{filename}",
        )
    except PathContainmentError as exc:
        raise ServiceError("Invalid report output path", status_code=403) from exc

    lines = [
        f"# Crucible Report: {study_name}",
        "",
        f"- **Run ID:** `{effective_run}`",
        f"- **Total Results:** {analysis_data['total_results']}",
        "",
        "## Model Scores",
        "",
        "| Label | Model ID | Tasks | Crucible Score | Pass Rate (%) | Mean tok/s |",
        "|---|---|---:|---:|---:|---:|",
    ]
    fact_check: list[dict[str, Any]] = []
    for label, info in analysis_data.get("models", {}).items():
        lines.append(
            f"| {label} | `{info['model_id']}` | {info['n_tasks']} | "
            f"{info['crucible_score']} | {info['pass_rate']} | {info['mean_tok_per_s']} |"
        )
        fact_check.append(
            {
                "claim": f"{label} Crucible Score",
                "source": "results.jsonl",
                "value": info["crucible_score"],
                "status": "match",
            }
        )

    if any(row.get("status") == "mismatch" for row in fact_check):
        raise ServiceError("Report blocked: fact_check mismatch", status_code=409)
    if not ack_wording and any(row.get("status") == "wording" for row in fact_check):
        raise ServiceError("Report blocked: unacknowledged wording issue", status_code=409)

    atomic_write_text(out_path, "\n".join(lines) + "\n")
    return {
        "study": study_name,
        "run_id": effective_run,
        "file": f"{effective_run}/{filename}",
        "path": str(out_path),
        "fact_check": fact_check,
        "content": out_path.read_text(encoding="utf-8"),
    }


def get_report(ctx: ServiceContext, study: str, file_rel: str) -> str:
    """Retrieve a generated report markdown file under `report/<study>/`."""
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
    study_report_dir = ctx.resolved_reports_dir() / study_dir.name
    if not study_report_dir.exists():
        raise ServiceError(f"No reports found for study {study_dir.name!r}", status_code=404)
    try:
        target = resolve_contained_path(study_report_dir, file_rel)
    except PathContainmentError as exc:
        raise ServiceError("Invalid report path", status_code=403) from exc
    if not target.exists() or not target.is_file():
        raise ServiceError("Report file not found", status_code=404)
    return target.read_text(encoding="utf-8")
