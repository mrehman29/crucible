"""Ollama verify-only backend."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx

from crucible.backends.base import (
    BackendError,
    LoadedInfo,
    auth_headers,
    is_loopback_endpoint,
)
from crucible.registry import register_backend
from crucible.schema import ModelSpec


def _root_url(endpoint: str) -> str:
    parsed = urlparse(endpoint)
    return f"{parsed.scheme}://{parsed.netloc}"


@register_backend("ollama")
class OllamaBackend:
    """Verify-only backend querying Ollama `/api/ps`, `/api/tags`, and `/v1/models`."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport
        self._last_env: dict[str, Any] = {
            "backend": "ollama",
            "backend_version": "",
            "engine": "ollama",
            "engine_version": "",
            "remote": False,
        }

    def managed(self, model: ModelSpec) -> bool:
        return False

    def launcher_available(self, model: ModelSpec) -> bool:
        return True

    def prepare(self, model: ModelSpec) -> None:
        return None

    def verify(self, model: ModelSpec) -> LoadedInfo:
        root = _root_url(model.serving.endpoint)
        headers = auth_headers(model)
        try:
            with httpx.Client(timeout=15.0, transport=self._transport) as client:
                tags_resp = client.get(f"{root}/api/tags", headers=headers)
                tags_resp.raise_for_status()
                tags_data = tags_resp.json()

                ps_data: dict[str, Any] = {}
                try:
                    ps_resp = client.get(f"{root}/api/ps", headers=headers)
                    if ps_resp.status_code == 200:
                        ps_data = ps_resp.json()
                except httpx.HTTPError:
                    ps_data = {}
        except httpx.HTTPError as exc:
            raise BackendError(
                f"Ollama unreachable at {root}: {exc}. "
                f"Run `ollama run {model.serving.server_model_key}` first."
            ) from exc

        running_list = [m for m in (ps_data.get("models") or []) if isinstance(m, dict)]
        running_match = next(
            (m for m in running_list if str(m.get("name", "")) == model.serving.server_model_key),
            None,
        )
        if running_match is None:
            available = [
                str(m.get("name", ""))
                for m in (tags_data.get("models") or [])
                if isinstance(m, dict)
            ]
            raise BackendError(
                f"Model {model.serving.server_model_key!r} is not currently loaded in Ollama "
                f"/api/ps (available={available}). "
                f"Run `ollama run {model.serving.server_model_key}`."
            )

        raw_ctx = running_match.get("context_length") or running_match.get("num_ctx")
        loaded_ctx: int | None = int(raw_ctx) if raw_ctx is not None else None
        warnings: list[str] = []
        if loaded_ctx is None:
            warnings.append("unverified_ctx: Ollama /api/ps did not report context_length")
        elif loaded_ctx < model.serving.ctx_len:
            raise BackendError(
                f"Loaded context length {loaded_ctx} < required {model.serving.ctx_len} "
                f"for {model.serving.server_model_key!r}"
            )

        remote = not is_loopback_endpoint(model.serving.endpoint)
        self._last_env = {
            "backend": "ollama",
            "backend_version": "",
            "engine": "ollama",
            "engine_version": "",
            "remote": remote,
        }
        return LoadedInfo(
            model_key=model.serving.server_model_key,
            loaded_ctx=loaded_ctx,
            fingerprint_sha256=model.artifact.sha256,
            engine="ollama",
            warnings=warnings,
            remote=remote,
        )

    def env_info(self) -> dict[str, Any]:
        return dict(self._last_env)

    def teardown(self, model: ModelSpec) -> None:
        return None
