"""YAML configuration loading, env-var expansion, and semantic validation."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, ValidationError

from crucible import smoke_suite as _smoke_suite  # noqa: F401 - ensures _smoke_math is registered
from crucible.metrics import is_supported_hypothesis_metric, unsupported_metric_message
from crucible.registry import (
    list_backends,
    list_reasoning_toggles,
    list_suites,
    load_plugins,
)
from crucible.schema import ModelSpec, StudySpec

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")
_PROTECTED_ENV_VARS = {"CRUCIBLE_SEED_HMAC_KEY", "CRUCIBLE_PRIVATE_SEEDS"}


class ConfigError(ValueError):
    """Raised when loading or validating a configuration file fails."""


class ValidationIssue(BaseModel):
    """Single validation error or warning with file/field path."""

    path: str
    code: str
    message: str


class ValidationResult(BaseModel):
    """Structured validation result (G02)."""

    valid: bool
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)


def expand_env_vars(value: Any, environ: Mapping[str, str] | None = None) -> Any:
    """Recursively expand ``${VAR:-default}`` and ``${VAR}`` in string values."""
    import os

    env = environ if environ is not None else os.environ

    if isinstance(value, str):

        def _replace(match: re.Match[str]) -> str:
            var_name = match.group(1)
            default = match.group(2)
            raw = env.get(var_name)
            if raw is not None and raw != "":
                return raw
            return default if default is not None else ""

        return _ENV_PATTERN.sub(_replace, value)
    if isinstance(value, list):
        return [expand_env_vars(item, env) for item in value]
    if isinstance(value, dict):
        normalized: dict[Any, Any] = {}
        for k, v in value.items():
            # PyYAML 1.1 parses unquoted `on:` / `off:` as bool True / False
            key = "on" if k is True else ("off" if k is False else k)
            if key == "thinking_modes" and isinstance(v, list):
                normalized[key] = [
                    "on" if item is True else ("off" if item is False else item) for item in v
                ]
            elif key == "reasoning" and isinstance(v, dict):
                r_norm = expand_env_vars(v, env)
                if "true" in r_norm:
                    r_norm["on"] = r_norm.pop("true")
                if "false" in r_norm:
                    r_norm["off"] = r_norm.pop("false")
                normalized[key] = r_norm
            else:
                normalized[key] = expand_env_vars(v, env)
        return normalized
    return value


def expand_allowlisted_env_vars(
    data: Any,
    *,
    allow_paths: set[str],
    forbidden_vars: set[str] | None = None,
    file_label: str = "config.yaml",
    environ: Mapping[str, str] | None = None,
) -> tuple[Any, list[ValidationIssue]]:
    """Normalize YAML keys and expand `${VAR}` only in `allow_paths`."""
    import os

    env = environ if environ is not None else os.environ
    blocked = set(_PROTECTED_ENV_VARS) | (forbidden_vars or set())
    issues: list[ValidationIssue] = []

    def _walk(node: Any, path: str, wildcard_path: str) -> Any:
        if isinstance(node, str):
            matches = list(_ENV_PATTERN.finditer(node))
            if not matches:
                return node
            if wildcard_path not in allow_paths:
                issues.append(
                    ValidationIssue(
                        path=f"{file_label}:{path}",
                        code="env_ref_not_allowed",
                        message=f"Environment variable expansion is not allowed in {path}",
                    )
                )
                return node
            for m in matches:
                var_name = m.group(1)
                if var_name in blocked or not var_name.endswith("_ENDPOINT"):
                    issues.append(
                        ValidationIssue(
                            path=f"{file_label}:{path}",
                            code="env_ref_not_allowed",
                            message=(
                                f"Variable {var_name!r} is not allowed in {path} "
                                "(only *_ENDPOINT variables may be expanded)"
                            ),
                        )
                    )
                    return node
            return expand_env_vars(node, env)

        if isinstance(node, list):
            return [
                _walk(
                    item,
                    f"{path}[{idx}]" if path else f"[{idx}]",
                    f"{wildcard_path}[]" if wildcard_path else "[]",
                )
                for idx, item in enumerate(node)
            ]

        if isinstance(node, dict):
            normalized: dict[Any, Any] = {}
            for k, v in node.items():
                key = "on" if k is True else ("off" if k is False else k)
                child_path = f"{path}.{key}" if path else str(key)
                child_wild = f"{wildcard_path}.{key}" if wildcard_path else str(key)
                if key == "thinking_modes" and isinstance(v, list):
                    normalized[key] = _walk(
                        [
                            "on" if item is True else ("off" if item is False else item)
                            for item in v
                        ],
                        child_path,
                        child_wild,
                    )
                elif key == "reasoning" and isinstance(v, dict):
                    r_norm = _walk(v, child_path, child_wild)
                    if "true" in r_norm:
                        r_norm["on"] = r_norm.pop("true")
                    if "false" in r_norm:
                        r_norm["off"] = r_norm.pop("false")
                    normalized[key] = r_norm
                else:
                    normalized[key] = _walk(v, child_path, child_wild)
            return normalized

        return node

    return _walk(data, "", ""), issues


def load_raw_yaml(path: Path) -> tuple[str, dict[str, Any]]:
    """Read raw YAML text and parse it into a dict without mutating raw text."""
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")
    raw_text = path.read_text(encoding="utf-8")
    return raw_text, parse_raw_yaml(raw_text, path)


def parse_raw_yaml(raw_text: str, path: Path | str) -> dict[str, Any]:
    """Parse YAML text already read from ``path`` into a top-level mapping.

    A syntax error is a ``ConfigError`` naming the file and position only: the parser's own
    message quotes the offending source lines, which may hold secrets, so it is not kept.
    """
    try:
        parsed = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark is not None else ""
        raise ConfigError(f"{path}: invalid YAML syntax{where}") from None
    if parsed is None:
        parsed = {}
    if not isinstance(parsed, dict):
        raise ConfigError(f"{path}: expected top-level YAML mapping, got {type(parsed).__name__}")
    return parsed


def _pydantic_issues(exc: ValidationError, file_label: str) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for err in exc.errors():
        loc_parts = [str(part) for part in err.get("loc", ())]
        loc = ".".join(loc_parts) if loc_parts else "<root>"
        issues.append(
            ValidationIssue(
                path=f"{file_label}:{loc}",
                code=str(err.get("type", "validation_error")),
                message=str(err.get("msg", "Invalid value")),
            )
        )
    return issues


def _mapping_field(data: Any, key: str) -> Any:
    """``data[key]`` when both levels are mappings, else None.

    Used only to peek at env-var names before schema validation: a malformed shape (for
    example ``serving: wrong`` or a list) must reach Pydantic and come back as a
    validation error with a field path, never raise here.
    """
    section = data.get(key) if isinstance(data, Mapping) else None
    return section if isinstance(section, Mapping) else None


def validate_model_data(
    data: dict[str, Any],
    *,
    expected_id: str | None = None,
    file_label: str = "model.yaml",
    environ: dict[str, str] | None = None,
) -> tuple[ModelSpec | None, ValidationResult]:
    """Expand allowlisted env vars and validate a ModelSpec dict."""
    load_plugins()
    raw_api_key_env = (_mapping_field(data, "serving") or {}).get("api_key_env")
    forbidden = {raw_api_key_env} if isinstance(raw_api_key_env, str) and raw_api_key_env else set()
    expanded, env_issues = expand_allowlisted_env_vars(
        data,
        allow_paths={"serving.endpoint"},
        forbidden_vars=forbidden,
        file_label=file_label,
        environ=environ,
    )
    errors: list[ValidationIssue] = list(env_issues)
    warnings: list[ValidationIssue] = []

    raw_api_key_env = (_mapping_field(expanded, "serving") or {}).get("api_key_env")
    if isinstance(raw_api_key_env, str) and raw_api_key_env.startswith(("sk-", "hf_", "ghp_")):
        errors.append(
            ValidationIssue(
                path=f"{file_label}:serving.api_key_env",
                code="secret_literal_rejected",
                message="api_key_env must be an env var name, never a literal secret key",
            )
        )

    raw_id = expanded.get("id")
    if expected_id is not None and isinstance(raw_id, str) and raw_id != expected_id:
        errors.append(
            ValidationIssue(
                path=f"{file_label}:id",
                code="id_filename_mismatch",
                message=f"Model id {raw_id!r} must match filename stem {expected_id!r}",
            )
        )

    spec: ModelSpec | None = None
    try:
        spec = ModelSpec.model_validate(expanded)
    except ValidationError as exc:
        errors.extend(_pydantic_issues(exc, file_label))

    if spec is not None:
        if spec.artifact.format != "api" and spec.artifact.hf_repo != "<VERIFY>":
            parts = spec.artifact.hf_repo.split("/")
            if len(parts) != 2 or not parts[0] or not parts[1]:
                errors.append(
                    ValidationIssue(
                        path=f"{file_label}:artifact.hf_repo",
                        code="invalid_hf_repo",
                        message="hf_repo must be 'owner/name' or '<VERIFY>'",
                    )
                )
        if spec.serving.backend not in set(list_backends()):
            errors.append(
                ValidationIssue(
                    path=f"{file_label}:serving.backend",
                    code="unknown_backend",
                    message=(
                        f"Unknown backend {spec.serving.backend!r}; "
                        f"registered: {', '.join(list_backends())}"
                    ),
                )
            )
        if spec.reasoning.toggle not in set(list_reasoning_toggles()):
            errors.append(
                ValidationIssue(
                    path=f"{file_label}:reasoning.toggle",
                    code="unknown_toggle",
                    message=(
                        f"Unknown reasoning toggle {spec.reasoning.toggle!r}; "
                        f"registered: {', '.join(list_reasoning_toggles())}"
                    ),
                )
            )
        if not spec.artifact.sha256 or (
            spec.artifact.sha256.startswith("<") and spec.artifact.sha256.endswith(">")
        ):
            warnings.append(
                ValidationIssue(
                    path=f"{file_label}:artifact.sha256",
                    code="missing_sha256",
                    message=(
                        "artifact.sha256 is not set; run scripts/model_fingerprint.py "
                        "before publishing"
                    ),
                )
            )

    return spec, ValidationResult(valid=len(errors) == 0, errors=errors, warnings=warnings)


def load_model_spec(path: Path, environ: dict[str, str] | None = None) -> ModelSpec:
    """Load and strictly validate a ModelSpec from ``models/<id>.yaml``."""
    raw_text, _ = load_raw_yaml(path)
    return model_spec_from_text(raw_text, path, environ=environ)


def model_spec_from_text(
    raw_text: str, path: Path, environ: dict[str, str] | None = None
) -> ModelSpec:
    """Strictly validate a ModelSpec from text already read from ``path``.

    Lets a caller parse exactly the bytes it also hashes (for example the analysis inputs
    fingerprint), instead of reading the file a second time.
    """
    raw = parse_raw_yaml(raw_text, path)
    spec, result = validate_model_data(
        raw,
        expected_id=path.stem,
        file_label=str(path),
        environ=environ,
    )
    if not result.valid or spec is None:
        msgs = "; ".join(f"{e.path}: {e.message}" for e in result.errors)
        raise ConfigError(f"Invalid model config {path}: {msgs}")
    return spec


def validate_study_data(
    data: dict[str, Any],
    *,
    models_dir: Path,
    expected_name: str | None = None,
    strict_suites: bool = True,
    known_suites: set[str] | None = None,
    file_label: str = "study.yaml",
    environ: dict[str, str] | None = None,
    model_specs: Mapping[str, ModelSpec] | None = None,
) -> tuple[StudySpec | None, ValidationResult]:
    """Validate a StudySpec dict with cross-references (no env expansion in study fields).

    ``model_specs`` (model id to parsed spec) supplies the referenced models already read by
    the caller, so the joint checks use exactly those bytes and no model file is read again;
    an id missing from it is an unknown model. Without it, models are read from
    ``models_dir`` as before.
    """
    load_plugins(models_dir.parent if models_dir else None)
    raw_private_env = (_mapping_field(data, "seeds") or {}).get("private_env")
    forbidden = {raw_private_env} if isinstance(raw_private_env, str) and raw_private_env else set()
    expanded, env_issues = expand_allowlisted_env_vars(
        data,
        allow_paths=set(),
        forbidden_vars=forbidden,
        file_label=file_label,
        environ=environ,
    )
    errors: list[ValidationIssue] = list(env_issues)
    warnings: list[ValidationIssue] = []

    spec: StudySpec | None = None
    try:
        spec = StudySpec.model_validate(expanded)
    except ValidationError as exc:
        errors.extend(_pydantic_issues(exc, file_label))
        return None, ValidationResult(valid=False, errors=errors, warnings=warnings)

    if expected_name is not None and spec.name != expected_name:
        errors.append(
            ValidationIssue(
                path=f"{file_label}:name",
                code="name_folder_mismatch",
                message=f"Study name {spec.name!r} must match folder name {expected_name!r}",
            )
        )

    # G22: 2 <= len(models) <= 8
    if len(spec.models) < 2:
        errors.append(
            ValidationIssue(
                path=f"{file_label}:models",
                code="too_few_models",
                message=f"Study must define at least 2 models (found {len(spec.models)})",
            )
        )
    elif len(spec.models) > 8:
        errors.append(
            ValidationIssue(
                path=f"{file_label}:models",
                code="too_many_models",
                message=f"Study must define at most 8 models (found {len(spec.models)})",
            )
        )

    # Resolve model YAMLs
    loaded_models: dict[str, ModelSpec] = {}
    for label, model_id in spec.models.items():
        model_path = models_dir / f"{model_id}.yaml"
        if model_specs is not None:
            captured = model_specs.get(model_id)
            if captured is None:
                errors.append(
                    ValidationIssue(
                        path=f"{file_label}:models.{label}",
                        code="unknown_model",
                        message=f"Model {model_id!r} not found at {model_path}",
                    )
                )
            else:
                loaded_models[label] = captured
            continue
        if not model_path.exists():
            errors.append(
                ValidationIssue(
                    path=f"{file_label}:models.{label}",
                    code="unknown_model",
                    message=f"Model {model_id!r} not found at {model_path}",
                )
            )
            continue
        try:
            loaded_models[label] = load_model_spec(model_path, environ=environ)
        except (ConfigError, FileNotFoundError) as exc:
            errors.append(
                ValidationIssue(
                    path=f"{file_label}:models.{label}",
                    code="invalid_model_ref",
                    message=str(exc),
                )
            )

    # Suites registered check
    registered = known_suites if known_suites is not None else set(list_suites())
    if strict_suites:
        for idx, suite_name in enumerate(spec.suites):
            if suite_name not in registered:
                errors.append(
                    ValidationIssue(
                        path=f"{file_label}:suites[{idx}]",
                        code="unknown_suite",
                        message=f"Suite {suite_name!r} is not registered",
                    )
                )

    # Comparisons
    for idx, comp in enumerate(spec.comparisons):
        if comp.a not in spec.models:
            errors.append(
                ValidationIssue(
                    path=f"{file_label}:comparisons[{idx}].a",
                    code="unknown_model_label",
                    message=f"Comparison {comp.id!r} references unknown model label {comp.a!r}",
                )
            )
        if comp.b not in spec.models:
            errors.append(
                ValidationIssue(
                    path=f"{file_label}:comparisons[{idx}].b",
                    code="unknown_model_label",
                    message=f"Comparison {comp.id!r} references unknown model label {comp.b!r}",
                )
            )
        if comp.a == comp.b:
            errors.append(
                ValidationIssue(
                    path=f"{file_label}:comparisons[{idx}]",
                    code="self_comparison",
                    message=f"Comparison {comp.id!r} cannot compare {comp.a!r} with itself",
                )
            )

    # Hypotheses
    for idx, hyp in enumerate(spec.hypotheses):
        if hyp.check is None:
            continue
        for c_idx, label in enumerate(hyp.check.compare):
            if label not in spec.models:
                errors.append(
                    ValidationIssue(
                        path=f"{file_label}:hypotheses[{idx}].check.compare[{c_idx}]",
                        code="unknown_model_label",
                        message=f"Hypothesis {hyp.id!r} references unknown label {label!r}",
                    )
                )
        if not is_supported_hypothesis_metric(hyp.check.metric, spec.suites):
            # Same list the analysis engine evaluates, so an unsupported metric is refused
            # at save and run preflight, before any run is spent.
            errors.append(
                ValidationIssue(
                    path=f"{file_label}:hypotheses[{idx}].check.metric",
                    code="unknown_metric",
                    message=unsupported_metric_message(hyp.id, hyp.check.metric),
                )
            )

    # Score weights
    if isinstance(spec.score_weights, dict):
        valid_quality_suites = (registered | set(spec.suites)) - {"s6_efficiency"}
        total_weight = 0.0
        for suite_key, weight in spec.score_weights.items():
            if suite_key not in valid_quality_suites:
                errors.append(
                    ValidationIssue(
                        path=f"{file_label}:score_weights.{suite_key}",
                        code="invalid_score_weights",
                        message=f"Unknown or non-quality suite {suite_key!r} in score_weights",
                    )
                )
            if weight < 0:
                errors.append(
                    ValidationIssue(
                        path=f"{file_label}:score_weights.{suite_key}",
                        code="invalid_score_weights",
                        message=f"Weight for {suite_key!r} must be >= 0",
                    )
                )
            total_weight += weight
        if total_weight <= 0:
            errors.append(
                ValidationIssue(
                    path=f"{file_label}:score_weights",
                    code="invalid_score_weights",
                    message="score_weights must sum to > 0",
                )
            )

    # Seeds
    if len(spec.seeds.public) == 0:
        errors.append(
            ValidationIssue(
                path=f"{file_label}:seeds.public",
                code="no_public_seeds",
                message="At least 1 public seed is required",
            )
        )
    elif len(spec.seeds.public) < 3:
        warnings.append(
            ValidationIssue(
                path=f"{file_label}:seeds.public",
                code="few_seeds",
                message=(
                    f"Only {len(spec.seeds.public)} public seed(s) configured; >= 3 recommended"
                ),
            )
        )

    # C-04 / S17: s3_longctx context length check
    s3_opts = spec.suite_options.get("s3_longctx")
    if isinstance(s3_opts, dict) and s3_opts.get("lengths") and loaded_models:
        lengths = [int(x) for x in s3_opts["lengths"]]
        max_len = max(lengths)
        explicit_budget = s3_opts.get("max_tokens_budget")
        min_ctx = min(m.serving.ctx_len for m in loaded_models.values())
        unbounded = explicit_budget is None and any(
            m.sampling.default.max_tokens is None for m in loaded_models.values()
        )
        if unbounded:
            issue = ValidationIssue(
                path=f"{file_label}:suite_options.s3_longctx.lengths",
                code="s3_exceeds_ctx",
                message=(
                    f"max(lengths)={max_len} with unbounded max_tokens (null) on at least one "
                    f"model against min ctx_len={min_ctx}; set max_tokens_budget or "
                    "allow_overflow: true"
                ),
            )
            if s3_opts.get("allow_overflow") is True:
                warnings.append(issue)
            else:
                errors.append(issue)
        else:
            if explicit_budget is not None:
                budget = int(explicit_budget)
            else:
                budgets = [m.sampling.default.max_tokens or 0 for m in loaded_models.values()]
                budget = max(budgets) if budgets else 0
            if max_len + budget > min_ctx:
                issue = ValidationIssue(
                    path=f"{file_label}:suite_options.s3_longctx.lengths",
                    code="s3_exceeds_ctx",
                    message=(
                        f"max(lengths)={max_len} + max_tokens_budget={budget} "
                        f"exceeds min model ctx_len={min_ctx}"
                    ),
                )
                if s3_opts.get("allow_overflow") is True:
                    warnings.append(issue)
                else:
                    errors.append(issue)

    return spec, ValidationResult(valid=len(errors) == 0, errors=errors, warnings=warnings)


def load_study_spec(
    study_dir: Path,
    *,
    models_dir: Path | None = None,
    strict_suites: bool = True,
    known_suites: set[str] | None = None,
    environ: dict[str, str] | None = None,
) -> StudySpec:
    """Load and validate ``studies/<name>/study.yaml``."""
    study_file = study_dir / "study.yaml" if study_dir.is_dir() else study_dir
    raw_text, _ = load_raw_yaml(study_file)
    return study_spec_from_text(
        raw_text,
        study_file,
        models_dir=models_dir,
        strict_suites=strict_suites,
        known_suites=known_suites,
        environ=environ,
    )


def study_spec_from_text(
    raw_text: str,
    study_file: Path,
    *,
    models_dir: Path | None = None,
    strict_suites: bool = True,
    known_suites: set[str] | None = None,
    environ: dict[str, str] | None = None,
    model_specs: Mapping[str, ModelSpec] | None = None,
) -> StudySpec:
    """Validate a StudySpec from text already read from ``study_file``.

    Same validation as ``load_study_spec``; lets a caller parse exactly the bytes it hashes.
    With ``model_specs``, the referenced models are validated from those parsed specs (see
    ``validate_study_data``) instead of being read from disk again.
    """
    resolved_models_dir = models_dir or (study_file.parent.parent.parent / "models")
    raw = parse_raw_yaml(raw_text, study_file)
    spec, result = validate_study_data(
        raw,
        models_dir=resolved_models_dir,
        expected_name=study_file.parent.name,
        strict_suites=strict_suites,
        known_suites=known_suites,
        file_label=str(study_file),
        environ=environ,
        model_specs=model_specs,
    )
    if not result.valid or spec is None:
        msgs = "; ".join(f"{e.path}: {e.message}" for e in result.errors)
        raise ConfigError(f"Invalid study config {study_file}: {msgs}")
    return spec


def load_hosts_config(
    hosts_path: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Load optional ``hosts.yaml`` entries if the file exists (expanding only hosts[].endpoint)."""
    path = hosts_path or Path("hosts.yaml")
    if not path.exists():
        return []
    _, raw = load_raw_yaml(path)
    expanded, issues = expand_allowlisted_env_vars(
        raw,
        allow_paths={"hosts[].endpoint"},
        file_label=str(path),
        environ=environ,
    )
    if issues:
        msgs = "; ".join(f"{i.path}: {i.message}" for i in issues)
        raise ConfigError(f"Invalid hosts config {path}: {msgs}")
    hosts = expanded.get("hosts", [])
    if not isinstance(hosts, list):
        raise ConfigError(f"{path}: 'hosts' must be a list")
    return [h for h in hosts if isinstance(h, dict)]
