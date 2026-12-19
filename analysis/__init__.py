"""Study-driven analysis entry point for Crucible."""

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from crucible.security import read_regular_bytes

from ._io import atomic_write_json, preflight_artifact_destinations
from .load import load_dataset
from .stats import analyze_dataset

# v14: the 50 ms speed decode window is compared in whole recorded microseconds (v13
# compared float differences, which can drop an exact 50 ms window).
# v15: comparison rows carry their identity (``kind``: overall or suite, and ``suite``), so
# a suite named like the overall metric stays distinct; non-finite timings (including
# finite values that overflow when scaled to microseconds) are excluded from speed and
# TTFT means instead of aborting the analysis or producing an infinite mean. Estimators,
# thresholds and finite-timing results are unchanged.
ANALYSIS_VERSION = "wp6-analysis-v15"


def _reject_nonfinite_constant(token: str) -> Any:
    raise ValueError("cached analysis contains a nonfinite JSON constant")


def _parse_finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("cached analysis contains an unrepresentable JSON number")
    return value


# Analysis versions whose suite-row p-values use the task-cluster sign-flip test and whose
# directional verdicts require the mean-score and exact-pass directions to agree. Reports
# describe that method only for summaries that record one of these versions (v14 changed
# only the speed-row boundary and v15 only row identity and non-finite telemetry, not the
# inference method). v13/v14 summaries lack row identity: readers treat their first
# comparison row as the overall row.
CURRENT_METHOD_VERSIONS = frozenset({"wp6-analysis-v13", "wp6-analysis-v14", ANALYSIS_VERSION})


def _inputs_fingerprint(
    dataset: Any, *, studies_dir: Path, models_dir: Path, requested_run_id: str | None = None
) -> str:
    """Digest of the analysis inputs, independent of where the checkout lives.

    Each input is identified by a path relative to its own root (results, studies or
    models directory) plus its bytes, together with the analysis scope (run id or pooled)
    and ``ANALYSIS_VERSION``. Identical inputs therefore hash the same in any checkout,
    while different raw files, specs, scope or engine version change the digest.

    Raw files and the study/model configs are hashed from the exact bytes the loader parsed
    (``dataset.source_contents`` and ``dataset.config_contents``), never re-read, so the
    digest always describes the rows and configuration the summary was computed from.
    """
    digest = hashlib.sha256()

    def add(path: str, data: bytes) -> None:
        encoded_path = path.encode("utf-8")
        digest.update(len(encoded_path).to_bytes(8, "big"))
        digest.update(encoded_path)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)

    def relative(path: Path, root: Path) -> str:
        resolved = path.resolve()
        try:
            return resolved.relative_to(root.resolve()).as_posix()
        except ValueError:
            # Outside the expected root: fall back to the file name, never an absolute path.
            return resolved.name

    results_root = Path(dataset.analysis_dir).parent.parent
    # The requested scope, not the run id the loader infers: a pooled request on a study with
    # a single run reads the same files as an explicit request for that run, but they are
    # different scopes (caveats bound to the run must not apply to the pooled report).
    scope = "pooled" if requested_run_id is None else f"run:{requested_run_id}"
    add("SCOPE", scope.encode())
    if len(dataset.source_contents) != len(dataset.source_files):
        raise ValueError("dataset.source_contents must hold the parsed bytes of every source file")
    contents = dict(zip(dataset.source_files, dataset.source_contents, strict=True))
    for source in sorted(dataset.source_files, key=lambda item: relative(Path(item), results_root)):
        add(f"results/{relative(Path(source), results_root)}", contents[source])
    # Study and model configs: the exact bytes the loader parsed, never a later read.
    config_keys = [f"studies/{dataset.study_name}/study.yaml"] + [
        f"models/{model_id}.yaml" for model_id in sorted(set(dataset.study.models.values()))
    ]
    missing = [key for key in config_keys if key not in dataset.config_contents]
    if missing:
        raise ValueError(f"dataset.config_contents lacks the parsed bytes of {missing}")
    for key in config_keys:
        add(key, dataset.config_contents[key])
    add("ANALYSIS_VERSION", ANALYSIS_VERSION.encode("ascii"))
    return digest.hexdigest()


def _charts_are_complete(analysis_dir: Path) -> bool:
    from crucible.service.report_evidence import require_plain_json

    manifest_path = analysis_dir / "charts" / "manifest.json"
    try:
        manifest = json.loads(
            read_regular_bytes(manifest_path).decode("utf-8"),
            parse_constant=_reject_nonfinite_constant,
            parse_float=_parse_finite_float,
        )
        require_plain_json(manifest)
        charts = manifest["charts"]
        return all(
            (p := analysis_dir.joinpath("charts", f"{chart['id']}{suffix}")).is_file()
            and not p.is_symlink()
            for chart in charts
            if chart.get("status") == "ok"
            for suffix in (".png", ".svg", "_1080.png")
        )
    except (OSError, TypeError, KeyError, ValueError, RecursionError):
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
        requested_run_id=run_id,
    )
    summary_path = dataset.analysis_dir / "summary.json"
    preflight_artifact_destinations(
        dataset.analysis_dir, dataset.study_name, run_id, results_dir=results_dir
    )
    if not force:
        try:
            from crucible.service.report_evidence import require_plain_json

            cached = json.loads(
                read_regular_bytes(summary_path).decode("utf-8"),
                parse_constant=_reject_nonfinite_constant,
                parse_float=_parse_finite_float,
            )
            require_plain_json(cached)
        except (OSError, ValueError, RecursionError):
            cached = None
        if (
            isinstance(cached, dict)
            and cached.get("run_id") == dataset.run_id
            and cached.get("inputs_fingerprint") == fingerprint
            and cached.get("analysis_version") == ANALYSIS_VERSION
            and cached.get("requested_scope")
            == ({"kind": "run", "run_id": run_id} if run_id is not None else {"kind": "pooled"})
            and _charts_are_complete(dataset.analysis_dir)
        ):
            fresh_sources = list(dataset.source_files)
            if cached.get("source_files") != fresh_sources:
                # Same inputs found at new paths (a moved checkout or a different results
                # root): keep the cached statistics but record where the inputs are now, so
                # the summary's provenance stays valid. Written atomically.
                cached["source_files"] = fresh_sources
                atomic_write_json(summary_path, cached)
            return cached
    return analyze_dataset(
        dataset,
        inputs_fingerprint=fingerprint,
        analysis_version=ANALYSIS_VERSION,
        requested_run_id=run_id,
    )


__all__ = [
    "ANALYSIS_VERSION",
    "CURRENT_METHOD_VERSIONS",
    "analyze_dataset",
    "analyze_study",
    "load_dataset",
]
