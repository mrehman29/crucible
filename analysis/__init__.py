"""Study-driven analysis entry point for Crucible."""

import json
from pathlib import Path
from typing import Any

from .load import load_dataset
from .stats import analyze_dataset


def analyze_study(
    *,
    study: str,
    run_id: str | None = None,
    results_dir: Path | None = None,
    studies_dir: Path | None = None,
    models_dir: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Load raw results, compute deterministic statistics, and persist artifacts."""
    dataset = load_dataset(
        study,
        run_id=run_id,
        results_dir=results_dir,
        studies_dir=studies_dir,
        models_dir=models_dir,
    )
    summary_path = dataset.analysis_dir / "summary.json"
    if not force and summary_path.is_file():
        summary_mtime = summary_path.stat().st_mtime_ns
        source_mtimes = [Path(source).stat().st_mtime_ns for source in dataset.source_files]
        cached = json.loads(summary_path.read_text(encoding="utf-8"))
        if (
            isinstance(cached, dict)
            and cached.get("run_id") == dataset.run_id
            and all(summary_mtime > source_mtime for source_mtime in source_mtimes)
        ):
            return cached
    return analyze_dataset(dataset)


__all__ = ["analyze_study", "load_dataset"]
