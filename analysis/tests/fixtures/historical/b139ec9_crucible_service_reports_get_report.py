# ruff: noqa
# Source: b139ec9:crucible/service/reports.py
def get_report(ctx: ServiceContext, study: str, file_rel: str) -> str:
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
    root = ctx.resolved_reports_dir() / study_dir.name
    if not root.exists():
        raise ServiceError(f"No reports found for study {study_dir.name!r}", status_code=404)
    try:
        target = regular_input_path(root, file_rel)
    except PathContainmentError as exc:
        raise ServiceError("Invalid report path", status_code=403) from exc
    try:
        return read_regular_bytes(target).decode("utf-8")
    except FileNotFoundError as exc:
        raise ServiceError("Report file not found", status_code=404) from exc
    except (OSError, ValueError) as exc:
        raise ServiceError("Unsafe or invalid report file", status_code=409) from exc
