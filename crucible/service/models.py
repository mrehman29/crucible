"""Model registry and check use cases."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx
import yaml

from crucible import backends as _backends  # noqa: F401
from crucible.backends.base import BackendError, LoadedInfo
from crucible.client import OpenAIClient
from crucible.config import (
    load_model_spec,
    load_raw_yaml,
    validate_model_data,
)
from crucible.registry import get_backend
from crucible.runner import atomic_write_text
from crucible.service import ServiceContext, ServiceError

# In-memory cache of last model check per model_id
_LAST_CHECKS: dict[str, dict[str, Any]] = {}


def _used_in_studies(ctx: ServiceContext, model_id: str) -> list[str]:
    studies_dir = ctx.resolved_studies_dir()
    if not studies_dir.exists():
        return []
    used: list[str] = []
    for study_yaml in sorted(studies_dir.glob("*/study.yaml")):
        if study_yaml.parent.name.startswith("_") and study_yaml.parent.name != "_ci_smoke":
            continue
        try:
            _, raw = load_raw_yaml(study_yaml)
            models = raw.get("models") or {}
            if isinstance(models, dict) and model_id in models.values():
                used.append(study_yaml.parent.name)
        except Exception:
            continue
    return used


def list_models(ctx: ServiceContext) -> list[dict[str, Any]]:
    """List all models in `models/*.yaml` with last check status."""
    models_dir = ctx.resolved_models_dir()
    if not models_dir.exists():
        return []
    items: list[dict[str, Any]] = []
    for path in sorted(models_dir.glob("*.yaml")):
        try:
            spec = load_model_spec(path)
            last = _LAST_CHECKS.get(spec.id)
            items.append(
                {
                    **spec.model_dump(),
                    "last_check": last,
                    "reachable": last["passed"] if last is not None else None,
                    "used_in": _used_in_studies(ctx, spec.id),
                }
            )
        except Exception as exc:
            items.append(
                {
                    "id": path.stem,
                    "display_name": path.stem,
                    "error": str(exc),
                    "last_check": None,
                    "reachable": False,
                }
            )
    return items


def get_model(ctx: ServiceContext, model_id: str) -> dict[str, Any]:
    """Return ModelSpec, raw YAML text, and `used_in` study names (G01, G20)."""
    path = ctx.resolved_models_dir() / f"{model_id}.yaml"
    if not path.exists():
        raise ServiceError(f"Model {model_id!r} not found", status_code=404)
    raw_text, _ = load_raw_yaml(path)
    spec = load_model_spec(path)
    return {
        "model": spec.model_dump(),
        "yaml": raw_text,
        "used_in": _used_in_studies(ctx, model_id),
        "last_check": _LAST_CHECKS.get(model_id),
    }


def _parse_model_payload(payload: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    if "yaml" in payload and isinstance(payload["yaml"], str):
        parsed = yaml.safe_load(payload["yaml"]) or {}
        if not isinstance(parsed, dict):
            raise ServiceError("YAML must be a mapping", status_code=422)
        return parsed, payload["yaml"]
    return payload, None


def create_model(
    ctx: ServiceContext,
    payload: dict[str, Any],
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Validate and optionally create `models/<id>.yaml` (G02)."""
    data, raw_yaml = _parse_model_payload(payload)
    model_id = str(data.get("id", "")).strip()
    spec, validation = validate_model_data(
        data,
        expected_id=model_id or None,
        file_label=f"models/{model_id or '<new>'}.yaml",
    )
    if dry_run:
        return validation.model_dump()
    if not validation.valid or spec is None:
        raise ServiceError(
            "Model validation failed",
            status_code=422,
            detail=validation.model_dump(),
        )
    target = ctx.resolved_models_dir() / f"{spec.id}.yaml"
    if target.exists():
        raise ServiceError(f"Model {spec.id!r} already exists", status_code=409)
    text = raw_yaml if raw_yaml is not None else yaml.safe_dump(data, sort_keys=False)
    atomic_write_text(target, text)
    return {"model": spec.model_dump(), "validation": validation.model_dump()}


def update_model(ctx: ServiceContext, model_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and update `models/<id>.yaml`."""
    target = ctx.resolved_models_dir() / f"{model_id}.yaml"
    if not target.exists():
        raise ServiceError(f"Model {model_id!r} not found", status_code=404)
    data, raw_yaml = _parse_model_payload(payload)
    spec, validation = validate_model_data(
        data,
        expected_id=model_id,
        file_label=f"models/{model_id}.yaml",
    )
    if not validation.valid or spec is None:
        raise ServiceError(
            "Model validation failed",
            status_code=422,
            detail=validation.model_dump(),
        )
    text = raw_yaml if raw_yaml is not None else yaml.safe_dump(data, sort_keys=False)
    atomic_write_text(target, text)
    return {"model": spec.model_dump(), "validation": validation.model_dump()}


def check_model(
    ctx: ServiceContext,
    model_id: str,
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Run G03 checks: endpoint, model_loaded, context_length, thinking_toggle, fingerprint."""
    path = ctx.resolved_models_dir() / f"{model_id}.yaml"
    if not path.exists():
        raise ServiceError(f"Model {model_id!r} not found", status_code=404)

    _, raw = load_raw_yaml(path)
    spec, validation = validate_model_data(raw, expected_id=model_id, file_label=str(path))
    checks: list[dict[str, Any]] = []
    if not validation.valid or spec is None:
        checks.append(
            {
                "name": "yaml_valid",
                "status": "fail",
                "detail": "; ".join(e.message for e in validation.errors),
            }
        )
        res = {
            "model_id": model_id,
            "checked_at": datetime.now(UTC).isoformat(),
            "passed": False,
            "checks": checks,
        }
        _LAST_CHECKS[model_id] = res
        return res

    backend = get_backend(spec.serving.backend)
    loaded_info: LoadedInfo | None = None
    try:
        loaded_info = backend.verify(spec)
        checks.append(
            {
                "name": "endpoint_reachable",
                "status": "pass",
                "detail": f"Reachable at {spec.serving.endpoint}",
            }
        )
        checks.append(
            {
                "name": "model_loaded",
                "status": "pass",
                "detail": f"Loaded {loaded_info.model_key}",
            }
        )
        if loaded_info.loaded_ctx is None:
            checks.append(
                {
                    "name": "context_length",
                    "status": "warn",
                    "detail": f"unverified_ctx (required={spec.serving.ctx_len})",
                }
            )
        else:
            ctx_ok = loaded_info.loaded_ctx >= spec.serving.ctx_len
            checks.append(
                {
                    "name": "context_length",
                    "status": "pass" if ctx_ok else "fail",
                    "detail": (
                        f"loaded_ctx={loaded_info.loaded_ctx}, required={spec.serving.ctx_len}"
                    ),
                }
            )
    except BackendError as exc:
        checks.append({"name": "endpoint_reachable", "status": "fail", "detail": str(exc)})
        checks.append({"name": "model_loaded", "status": "fail", "detail": str(exc)})
        checks.append(
            {
                "name": "context_length",
                "status": "fail",
                "detail": "skipped (endpoint/model unavailable)",
            }
        )

    # 2-request thinking-toggle check
    if loaded_info is not None:
        client = OpenAIClient(retry_delays=(0.05,), transport=transport)
        prompt = [{"role": "user", "content": "Reply with OK."}]
        if spec.reasoning.supports_thinking:
            c_on = client.complete(spec, prompt, thinking=True, seed=1)
            c_off = client.complete(spec, prompt, thinking=False, seed=1)
            toggle_ok = c_on.error is None and c_off.error is None
            detail = (
                f"on_source={c_on.reasoning_source}, off_source={c_off.reasoning_source}"
                if toggle_ok
                else f"errors: on={c_on.error}, off={c_off.error}"
            )
            checks.append(
                {
                    "name": "thinking_toggle",
                    "status": "pass" if toggle_ok else "fail",
                    "detail": detail,
                }
            )
        else:
            c_off = client.complete(spec, prompt, thinking=False, seed=1)
            checks.append(
                {
                    "name": "thinking_toggle",
                    "status": "pass" if c_off.error is None else "fail",
                    "detail": "supports_thinking=false; verified non-thinking request",
                }
            )
    else:
        checks.append(
            {
                "name": "thinking_toggle",
                "status": "fail",
                "detail": "skipped (model not loaded)",
            }
        )

    # Fingerprint check
    sha = spec.artifact.sha256 or ""
    fp_ok = len(sha) == 64 and not sha.startswith("<")
    checks.append(
        {
            "name": "fingerprint",
            "status": "pass" if fp_ok else "warn",
            "detail": f"sha256={sha[:12]}..." if fp_ok else "artifact.sha256 not populated",
        }
    )

    # Operational checks (LM Studio JIT/TTL/parallel)
    if loaded_info is not None:
        for op in loaded_info.operational_checks:
            checks.append(
                {
                    "name": op.name,
                    "status": "warn" if op.status in {"detected", "unqueryable"} else "pass",
                    "state": op.status,
                    "detail": op.detail,
                }
            )

    passed = all(c["status"] != "fail" for c in checks)
    result = {
        "model_id": model_id,
        "checked_at": datetime.now(UTC).isoformat(),
        "passed": passed,
        "checks": checks,
    }
    _LAST_CHECKS[model_id] = result
    return result
