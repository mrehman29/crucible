"""Deterministic, privacy-preserving loading of frozen Result JSONL records."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from crucible.config import load_model_spec, load_study_spec
from crucible.runner import validate_run_id
from crucible.schema import Result, StudySpec
from crucible.security import resolve_contained_path


class AnalysisError(ValueError):
    """An input or analysis condition that cannot produce a trustworthy summary."""


@dataclass(frozen=True)
class Dataset:
    study: StudySpec
    study_name: str
    run_id: str | None
    records: tuple[dict[str, Any], ...]
    source_files: tuple[str, ...]
    errors: tuple[dict[str, str], ...]
    warnings: tuple[dict[str, str], ...]
    models: dict[str, dict[str, Any]]
    analysis_dir: Path


def _safe_record(result: Result) -> dict[str, Any]:
    """Dump a Result while excluding raw/private seed material."""
    record = result.model_dump(mode="json")
    record.pop("seed", None)
    meta = record.get("meta")
    if isinstance(meta, dict):
        meta.pop("seed_key", None)
        meta.pop("private_seed", None)
    if result.seed_set == "private":
        record["private_seed_masked"] = True
    else:
        record["pairing_seed"] = str(result.seed)
    return record


def _record_key(result: Result) -> tuple[Any, ...]:
    return (
        result.run_id,
        result.suite,
        result.task_id,
        result.model_id,
        result.thinking,
        result.seed_set,
        result.seed,
    )


def load_dataset(
    study_name: str,
    *,
    run_id: str | None = None,
    results_dir: Path | None = None,
    studies_dir: Path | None = None,
    models_dir: Path | None = None,
) -> Dataset:
    """Load and validate all usable raw records for a study in stable order."""
    resolved_studies = studies_dir or Path("studies")
    resolved_results = results_dir or Path("results")
    resolved_models = models_dir or Path("models")
    study_dir = resolve_contained_path(resolved_studies, study_name)
    if not study_dir.is_dir() or not (study_dir / "study.yaml").is_file():
        raise AnalysisError(f"Study {study_name!r} not found")
    if run_id is not None:
        try:
            validate_run_id(run_id)
        except ValueError as exc:
            raise AnalysisError(str(exc)) from exc
    study = load_study_spec(study_dir, models_dir=resolved_models, strict_suites=False)
    if study.name != study_name:
        raise AnalysisError(f"Study name mismatch: expected {study_name!r}")

    raw_root = resolve_contained_path(resolved_results, f"{study_name}/raw")
    paths = sorted(
        path
        for path in raw_root.glob("**/*.jsonl")
        if path.is_file() and (run_id is None or path.parent.name == run_id)
    )
    if not paths:
        suffix = f" for run {run_id!r}" if run_id else ""
        raise AnalysisError(f"No usable raw JSONL results found for study {study_name!r}{suffix}")

    expected_labels = set(study.models)
    records: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    seen: set[tuple[Any, ...]] = set()
    for path in paths:
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            location = f"{path}:{line_number}"
            try:
                raw = json.loads(line)
                result = Result.model_validate(raw)
            except (json.JSONDecodeError, ValueError, TypeError) as exc:
                errors.append(
                    {"source": location, "message": f"invalid Result: {type(exc).__name__}"}
                )
                continue
            if result.study != study_name:
                errors.append({"source": location, "message": "record belongs to another study"})
                continue
            if run_id is not None and result.run_id != run_id:
                errors.append({"source": location, "message": "record belongs to another run"})
                continue
            if result.model_label not in expected_labels:
                errors.append({"source": location, "message": "unknown model label"})
                continue
            key = _record_key(result)
            if key in seen:
                errors.append({"source": location, "message": "duplicate observation key"})
                continue
            seen.add(key)
            records.append(_safe_record(result))
    if errors:
        raise AnalysisError(
            f"Refusing analysis of {study_name!r}: {len(errors)} invalid record(s); "
            f"first source {errors[0]['source']}"
        )

    models: dict[str, dict[str, Any]] = {}
    for label, model_id in sorted(study.models.items()):
        try:
            spec = load_model_spec(resolved_models / f"{model_id}.yaml")
            models[label] = {
                "id": spec.id,
                "display_name": spec.display_name,
                "tags": dict(spec.tags),
                "engine": spec.serving.engine,
            }
        except (OSError, ValueError) as exc:
            raise AnalysisError(f"Unable to load model metadata for label {label!r}") from exc
    records.sort(
        key=lambda row: (
            row["run_id"],
            row["suite"],
            row["task_id"],
            row["model_label"],
            row["thinking"],
            row["seed_set"],
        )
    )
    warnings: list[dict[str, str]] = []
    present_suites = {str(row["suite"]) for row in records}
    for suite in study.suites:
        if suite not in present_suites:
            warnings.append(
                {
                    "code": "missing_suite",
                    "message": f"Configured suite {suite!r} has no records",
                    "source": study_name,
                }
            )
    declared_modes = {str(mode) for mode in study.thinking_modes}
    for row in records:
        mode = "on" if row["thinking"] else "off"
        if mode not in declared_modes:
            warnings.append(
                {
                    "code": "unsupported_thinking_mode",
                    "message": f"Record uses undeclared thinking mode {mode!r}",
                    "source": str(row["task_id"]),
                }
            )
    run_ids = sorted({str(row["run_id"]) for row in records})
    effective_run = run_id or (run_ids[0] if len(run_ids) == 1 else None)
    return Dataset(
        study=study,
        study_name=study_name,
        run_id=effective_run,
        records=tuple(records),
        source_files=tuple(str(path) for path in paths),
        errors=tuple(errors),
        warnings=tuple(warnings),
        models=models,
        analysis_dir=resolved_results / study_name / "analysis",
    )


__all__ = ["AnalysisError", "Dataset", "load_dataset"]
