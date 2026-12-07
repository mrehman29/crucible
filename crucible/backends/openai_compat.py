"""Verify-only OpenAI-compatible backend."""

from __future__ import annotations

from typing import Any

import httpx

from crucible.backends.base import (
    BackendError,
    LoadedInfo,
    auth_headers,
    is_loopback_endpoint,
)
from crucible.registry import register_backend
from crucible.schema import ModelSpec


@register_backend("openai_compat")
class OpenAICompatBackend:
    """Verify-only backend for any OpenAI-compatible `/v1/models` endpoint."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport
        self._last_env: dict[str, Any] = {
            "backend": "openai_compat",
            "backend_version": "1.0",
            "engine": "openai_compat",
            "engine_version": "",
            "remote": True,
        }

    def managed(self, model: ModelSpec) -> bool:
        return False

    def launcher_available(self, model: ModelSpec) -> bool:
        return True

    def prepare(self, model: ModelSpec) -> None:
        # Verify-only backend; nothing to start locally.
        return None

    def verify(self, model: ModelSpec) -> LoadedInfo:
        url = f"{model.serving.endpoint.rstrip('/')}/models"
        headers = auth_headers(model)
        try:
            with httpx.Client(timeout=15.0, transport=self._transport) as client:
                resp = client.get(url, headers=headers)
                resp.raise_for_status()
                payload = resp.json()
        except httpx.HTTPError as exc:
            raise BackendError(
                f"Endpoint unreachable at {url}: {exc}. "
                f"Ensure the server is running and serving {model.serving.server_model_key!r}."
            ) from exc

        models = payload.get("data") or []
        ids = [str(item.get("id", "")) for item in models if isinstance(item, dict)]
        if model.serving.server_model_key not in ids:
            raise BackendError(
                f"Expected model {model.serving.server_model_key!r} not found at {url}; "
                f"loaded models: {ids or ['<none>']}"
            )

        matched = next(
            (
                item
                for item in models
                if isinstance(item, dict) and item.get("id") == model.serving.server_model_key
            ),
            {},
        )
        raw_ctx = matched.get("context_length") or matched.get("max_context_length")
        loaded_ctx: int | None = int(raw_ctx) if raw_ctx is not None else None
        warnings: list[str] = []
        if loaded_ctx is None:
            warnings.append("unverified_ctx: endpoint did not report context_length")
        elif loaded_ctx < model.serving.ctx_len:
            raise BackendError(
                f"Loaded context length {loaded_ctx} < required {model.serving.ctx_len} "
                f"for {model.serving.server_model_key!r}"
            )

        remote = not is_loopback_endpoint(model.serving.endpoint)
        self._last_env = {
            "backend": "openai_compat",
            "backend_version": "1.0",
            "engine": model.serving.engine,
            "engine_version": "",
            "remote": remote,
        }
        return LoadedInfo(
            model_key=model.serving.server_model_key,
            loaded_ctx=loaded_ctx,
            fingerprint_sha256=model.artifact.sha256,
            engine=model.serving.engine,
            backend_version="1.0",
            warnings=warnings,
            remote=remote,
        )

    def env_info(self) -> dict[str, Any]:
        return dict(self._last_env)

    def teardown(self, model: ModelSpec) -> None:
        return None
