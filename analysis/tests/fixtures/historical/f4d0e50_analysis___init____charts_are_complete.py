# ruff: noqa
# Source: f4d0e50:analysis/__init__.py
def _charts_are_complete(analysis_dir: Path) -> bool:
    manifest_path = analysis_dir / "charts" / "manifest.json"
    if not manifest_path.is_file():
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        charts = manifest["charts"]
        return all(
            analysis_dir.joinpath("charts", f"{chart['id']}{suffix}").is_file()
            for chart in charts
            if chart.get("status") == "ok"
            for suffix in (".png", ".svg", "_1080.png")
        )
    except (OSError, TypeError, KeyError, ValueError):
        return False
