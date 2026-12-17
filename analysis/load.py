"""Deterministic, privacy-preserving loading of frozen Result JSONL records."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from crucible.config import (
    ConfigError,
    model_spec_from_text,
    parse_raw_yaml,
    study_spec_from_text,
)
from crucible.runner import validate_run_id
from crucible.schema import ModelSpec, Result, StudySpec
from crucible.security import PathContainmentError, resolve_contained_path


class AnalysisError(ValueError):
    """An input or analysis condition that cannot produce a trustworthy summary."""


class StudyNotFoundError(AnalysisError):
    """The requested study does not exist (HTTP 404). Every other ``AnalysisError``, an
    existing study's missing model reference included, is an input error (HTTP 422)."""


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
    # The exact bytes each source file had when it was parsed (same order as source_files).
    # The inputs fingerprint hashes these, never a second read, so a file appended to after
    # parsing cannot lend its newer fingerprint to the older rows.
    source_contents: tuple[bytes, ...] = field(default=(), repr=False, compare=False)
    # The exact bytes of the configs parsed into ``study`` and ``models``, keyed by
    # ``studies/<name>/study.yaml`` and ``models/<id>.yaml``; fingerprinted, never re-read.
    config_contents: dict[str, bytes] = field(default_factory=dict, repr=False, compare=False)


def _safe_record(result: Result) -> dict[str, Any]:
    """Dump a Result while excluding raw/private seed material."""
    record = result.model_dump(mode="json")
    record.pop("seed", None)
    meta = record.get("meta")
    if isinstance(meta, dict):
        meta.pop("seed_key", None)
        meta.pop("private_seed", None)
    # Whether the raw record carried timing at all. The frozen schema defaults both fields to
    # 0.0, so a measured zero-length decode window and a legacy record without timing look
    # alike after validation; only the fields present in the raw JSON tell them apart.
    record["timing_recorded"] = bool({"latency_s", "ttft_s"} & result.model_fields_set)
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
        raise StudyNotFoundError(f"Study {study_name!r} not found")
    if run_id is not None:
        try:
            validate_run_id(run_id)
        except ValueError as exc:
            raise AnalysisError(str(exc)) from exc
    config_contents: dict[str, bytes] = {}

    def read_config(path: Path, key: str) -> str:
        # One read per config: these bytes are parsed here and fingerprinted later.
        data = path.read_bytes()
        config_contents[key] = data
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AnalysisError(f"Configuration file is not UTF-8: {path}") from exc

    study_file = study_dir / "study.yaml"
    study_text = read_config(study_file, f"studies/{study_name}/study.yaml")
    # Read each referenced model once, before the study is validated: the joint checks (for
    # example the long-context budget against ctx_len) then run on exactly the bytes that
    # are parsed into the metadata below and fingerprinted, never on a later read.
    model_specs: dict[str, ModelSpec] = {}
    try:
        raw_study = parse_raw_yaml(study_text, study_file)
    except ConfigError as exc:
        raise AnalysisError(f"Invalid study configuration: {exc}") from exc
    raw_models = raw_study.get("models") if isinstance(raw_study, dict) else None
    if isinstance(raw_models, dict):
        for model_id in sorted({str(value) for value in raw_models.values()}):
            try:
                model_path = resolve_contained_path(resolved_models, f"{model_id}.yaml")
            except PathContainmentError:
                continue  # reported by study validation as an unknown model
            if not model_path.is_file():
                continue  # likewise: an existing study with a missing model is a 422
            try:
                # Read the contained target once, but validate its id against the logical
                # name the study references (models/<id>.yaml), not the target's file name:
                # an in-root alias A.yaml -> B.yaml must not pass as model A with id B.
                model_specs[model_id] = model_spec_from_text(
                    read_config(model_path, f"models/{model_id}.yaml"),
                    resolved_models / f"{model_id}.yaml",
                )
            except (ConfigError, ValueError) as exc:
                raise AnalysisError(f"Invalid model configuration: {exc}") from exc
    try:
        study = study_spec_from_text(
            study_text,
            study_file,
            models_dir=resolved_models,
            strict_suites=False,
            model_specs=model_specs,
        )
    except ConfigError as exc:
        # An invalid study (for example an older one with an unsupported hypothesis metric)
        # is an analysis input error, reported as such (HTTP 422), not a server failure.
        raise AnalysisError(f"Invalid study configuration: {exc}") from exc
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
    contents: list[bytes] = []
    for path in paths:
        # Read once: these bytes are both parsed here and fingerprinted later.
        data = path.read_bytes()
        contents.append(data)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AnalysisError(f"Raw results file is not UTF-8: {path}") from exc
        for line_number, line in enumerate(text.splitlines(), 1):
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
            # Validated above from the same captured bytes: no second read.
            spec = model_specs[model_id]
            models[label] = {
                "id": spec.id,
                "display_name": spec.display_name,
                "tags": dict(spec.tags),
                "engine": spec.serving.engine,
            }
        except (KeyError, ValueError) as exc:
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
        source_contents=tuple(contents),
        config_contents=config_contents,
        errors=tuple(errors),
        warnings=tuple(warnings),
        models=models,
        analysis_dir=resolved_results / study_name / "analysis",
    )


__all__ = ["AnalysisError", "Dataset", "load_dataset"]
