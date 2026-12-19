# ruff: noqa
# Source: acb7fd5:crucible/service/analysis.py
def get_chart_bytes(ctx: ServiceContext, study: str, chart_id: str, ext: str) -> tuple[bytes, str]:
    """Render a registered chart with the full service context."""
    if ext not in {"png", "svg"}:
        raise ServiceError("Unsupported chart extension; use png or svg", status_code=400)
    study = _known_chart_study(ctx, study)
    from analysis.charts import ChartNotApplicableError, SummaryCaptureError

    try:
        renderer = get_chart(chart_id)
    except KeyError as exc:
        raise ServiceError(str(exc), status_code=404) from exc
    try:
        data = renderer(
            study=study,
            ext=ext,
            results_dir=ctx.resolved_results_dir(),
            studies_dir=ctx.resolved_studies_dir(),
            models_dir=ctx.resolved_models_dir(),
        )
    except SummaryCaptureError as exc:
        raise ServiceError(
            f"Analysis summary is unavailable or invalid; re-run "
            f"`{analysis_recovery_command(study)}`",
            status_code=exc.status_code,
        ) from exc
    except ChartNotApplicableError as exc:
        raise ServiceError("Chart is not applicable to this analysis", status_code=422) from exc
    except PathContainmentError as exc:
        raise ServiceError("Invalid study path", status_code=403) from exc
    except Exception as exc:
        raise ServiceError(
            f"Chart {chart_id!r} failed for study {study!r}", status_code=500
        ) from exc
    media = "image/svg+xml" if ext == "svg" else "image/png"
    return bytes(data), media
