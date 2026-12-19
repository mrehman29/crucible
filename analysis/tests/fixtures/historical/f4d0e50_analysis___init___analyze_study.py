# ruff: noqa
# Source: f4d0e50:analysis/__init__.py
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
    if not force and summary_path.is_file():
        try:
            cached = json.loads(
                summary_path.read_text(encoding="utf-8"),
                parse_constant=_reject_nonfinite_constant,
                parse_float=_parse_finite_float,
            )
        except (OSError, ValueError, RecursionError):
            cached = None
        if (
            isinstance(cached, dict)
            and cached.get("run_id") == dataset.run_id
            and cached.get("inputs_fingerprint") == fingerprint
            and cached.get("analysis_version") == ANALYSIS_VERSION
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
