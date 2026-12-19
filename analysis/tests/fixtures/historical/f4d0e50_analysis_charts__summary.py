# ruff: noqa
# Source: f4d0e50:analysis/charts.py
def _summary(results_dir: Path, study: str) -> dict[str, Any]:
    path = resolve_contained_path(results_dir, f"{study}/analysis/summary.json")
    if not path.is_file():
        raise FileNotFoundError(f"Analysis summary not found for {study!r}")
    loaded = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError("analysis summary must be an object")
    return loaded
