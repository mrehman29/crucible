# ruff: noqa
# Source: f4d0e50:crucible/service/analysis.py
def get_charts_zip(ctx: ServiceContext, study: str) -> bytes:
    """Bundle persisted chart variants and a stable manifest into a ZIP."""
    try:
        chart_dir = resolve_contained_path(ctx.resolved_results_dir(), f"{study}/analysis/charts")
    except PathContainmentError as exc:
        raise ServiceError("Invalid study path", status_code=403) from exc
    with analysis_lock(ctx, study, exclusive=False):
        if not chart_dir.is_dir():
            raise ServiceError(
                "Analysis charts are not available; run analyze first", status_code=404
            )
        manifest = chart_dir / "manifest.json"
        allowed = None
        if manifest.exists():
            loaded = json.loads(manifest.read_text(encoding="utf-8"))
            allowed = {
                f"{item['id']}{suffix}"
                for item in loaded.get("charts", [])
                if item.get("status") == "ok"
                for suffix in (".png", ".svg", "_1080.png")
            }
        files = sorted(
            path
            for path in chart_dir.iterdir()
            if path.is_file()
            and path.name != "manifest.json"
            and (allowed is None or path.name in allowed)
        )
        if not files:
            raise ServiceError("Analysis produced no chart files", status_code=500)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                info = zipfile.ZipInfo(path.name)
                info.date_time = (1980, 1, 1, 0, 0, 0)
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, path.read_bytes())
            if manifest.exists():
                info = zipfile.ZipInfo("manifest.json")
                info.date_time = (1980, 1, 1, 0, 0, 0)
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, manifest.read_bytes())
        return buf.getvalue()
