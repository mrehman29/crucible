"""Study-driven analysis entry point for Crucible."""

import hashlib
import json
from pathlib import Path
from typing import Any

from .load import load_dataset
from .stats import analyze_dataset

ANALYSIS_VERSION = "wp4-analysis-v5"


def _inputs_fingerprint(dataset: Any, *, studies_dir: Path, models_dir: Path) -> str:
    digest = hashlib.sha256()

    def add(path: str, data: bytes) -> None:
        encoded_path = path.encode("utf-8")
        digest.update(len(encoded_path).to_bytes(8, "big"))
        digest.update(encoded_path)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)

    for source in dataset.source_files:
        source_path = Path(source)
        add(str(source_path), source_path.read_bytes())
    study_path = studies_dir / dataset.study_name / "study.yaml"
    add(str(study_path), study_path.read_bytes())
    for model_id in sorted(set(dataset.study.models.values())):
        model_path = models_dir / f"{model_id}.yaml"
        add(str(model_path), model_path.read_bytes())
    add("ANALYSIS_VERSION", ANALYSIS_VERSION.encode("ascii"))
    return digest.hexdigest()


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
    fingerprint = _inputs_fingerprint(
        dataset,
        studies_dir=studies_dir or Path("studies"),
        models_dir=models_dir or Path("models"),
    )
    summary_path = dataset.analysis_dir / "summary.json"
    if not force and summary_path.is_file():
        try:
            cached = json.loads(summary_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cached = None
        if (
            isinstance(cached, dict)
            and cached.get("run_id") == dataset.run_id
            and cached.get("inputs_fingerprint") == fingerprint
            and _charts_are_complete(dataset.analysis_dir)
        ):
            return cached
    return analyze_dataset(dataset, inputs_fingerprint=fingerprint)


__all__ = ["ANALYSIS_VERSION", "analyze_dataset", "analyze_study", "load_dataset"]
