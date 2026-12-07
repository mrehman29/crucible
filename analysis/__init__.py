"""Study-driven analysis entry point for Crucible."""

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
) -> dict[str, Any]:
    """Load raw results, compute deterministic statistics, and persist artifacts."""
    dataset = load_dataset(
        study,
        run_id=run_id,
        results_dir=results_dir,
        studies_dir=studies_dir,
        models_dir=models_dir,
    )
    return analyze_dataset(dataset)


__all__ = ["analyze_study", "load_dataset"]
