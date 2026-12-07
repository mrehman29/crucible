"""Study management and validation use cases."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import yaml

from crucible.config import load_raw_yaml, load_study_spec, validate_study_data
from crucible.runner import atomic_write_text
from crucible.security import PathContainmentError, resolve_contained_path
from crucible.service import ServiceContext, ServiceError

_STUDY_NAME_RE = re.compile(r"^[a-z0-9_-]+$")


def _resolve_study_dir(studies_dir: Path, name: str, *, field: str = "name") -> Path:
    if not name or not _STUDY_NAME_RE.match(name):
        raise ServiceError(
            f"Invalid study {field} {name!r}: must match ^[a-z0-9_-]+$",
            status_code=422,
        )
    try:
        return resolve_contained_path(studies_dir, name)
    except PathContainmentError as exc:
        raise ServiceError(f"Invalid study {field} path: {name!r}", status_code=403) from exc


def list_studies(ctx: ServiceContext) -> list[dict[str, Any]]:
    """List all studies in `studies/*/study.yaml`."""
    studies_dir = ctx.resolved_studies_dir()
    if not studies_dir.exists():
        return []
    items: list[dict[str, Any]] = []
    for path in sorted(studies_dir.glob("*/study.yaml")):
        folder = path.parent.name
        if folder == "_template":
            continue
        try:
            spec = load_study_spec(
                path.parent,
                models_dir=ctx.resolved_models_dir(),
                strict_suites=False,
            )
            items.append(spec.model_dump())
        except Exception as exc:
            items.append({"name": folder, "title": folder, "error": str(exc)})
    return items


def get_study(ctx: ServiceContext, name: str) -> dict[str, Any]:
    """Return StudySpec and raw YAML text (G06)."""
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), name)
    study_file = study_dir / "study.yaml"
    if not study_file.exists():
        raise ServiceError(f"Study {name!r} not found", status_code=404)
    raw_text, parsed = load_raw_yaml(study_file)
    spec, validation = validate_study_data(
        parsed,
        models_dir=ctx.resolved_models_dir(),
        expected_name=study_dir.name,
        strict_suites=False,
        file_label=str(study_file),
    )
    return {
        "study": spec.model_dump() if spec is not None else parsed,
        "yaml": raw_text,
        "validation": validation.model_dump(),
    }


def create_study(
    ctx: ServiceContext,
    name: str,
    *,
    from_study: str = "_template",
) -> dict[str, Any]:
    """Create a new study by copying `studies/<from_study>` (G06)."""
    studies_dir = ctx.resolved_studies_dir()
    src_dir = _resolve_study_dir(studies_dir, from_study, field="from_study")
    dst_dir = _resolve_study_dir(studies_dir, name, field="name")
    if not (src_dir / "study.yaml").exists():
        raise ServiceError(f"Source study template {from_study!r} not found", status_code=404)
    if dst_dir.exists():
        raise ServiceError(f"Study {name!r} already exists", status_code=409)

    shutil.copytree(src_dir, dst_dir)
    dst_yaml = dst_dir / "study.yaml"
    _, parsed = load_raw_yaml(dst_yaml)
    parsed["name"] = name
    atomic_write_text(dst_yaml, yaml.safe_dump(parsed, sort_keys=False))
    return get_study(ctx, name)


def update_study(
    ctx: ServiceContext,
    name: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Validate and update `studies/<name>/study.yaml` (G02, G06)."""
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), name)
    study_file = study_dir / "study.yaml"
    if not study_file.exists():
        raise ServiceError(f"Study {name!r} not found", status_code=404)
    if "yaml" in payload and isinstance(payload["yaml"], str):
        parsed = yaml.safe_load(payload["yaml"]) or {}
        raw_yaml: str | None = payload["yaml"]
    else:
        parsed = payload
        raw_yaml = None
    if not isinstance(parsed, dict):
        raise ServiceError("Study payload must be a YAML mapping", status_code=422)

    spec, validation = validate_study_data(
        parsed,
        models_dir=ctx.resolved_models_dir(),
        expected_name=study_dir.name,
        strict_suites=False,
        file_label=f"studies/{name}/study.yaml",
    )
    if not validation.valid or spec is None:
        raise ServiceError(
            "Study validation failed",
            status_code=422,
            detail=validation.model_dump(),
        )
    text = raw_yaml if raw_yaml is not None else yaml.safe_dump(parsed, sort_keys=False)
    atomic_write_text(study_file, text)
    return {"study": spec.model_dump(), "validation": validation.model_dump()}


def validate_study(
    ctx: ServiceContext,
    name: str,
    *,
    strict_suites: bool = True,
) -> dict[str, Any]:
    """Validate `studies/<name>/study.yaml` and return ValidationResult (G02)."""
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), name)
    study_file = study_dir / "study.yaml"
    if not study_file.exists():
        raise ServiceError(f"Study {name!r} not found", status_code=404)
    _, parsed = load_raw_yaml(study_file)
    _, validation = validate_study_data(
        parsed,
        models_dir=ctx.resolved_models_dir(),
        expected_name=study_dir.name,
        strict_suites=strict_suites,
        file_label=f"studies/{name}/study.yaml",
    )
    return validation.model_dump()
