"""Backend protocol, LoadedInfo, and shared backend helpers."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable
from urllib.parse import urlparse

from crucible.schema import ModelSpec


class BackendError(RuntimeError):
    """Raised when backend preparation, verification, or teardown fails."""


@dataclass
class OperationalCheck:
    """Operational setting probe result (e.g. LM Studio JIT/TTL/parallel)."""

    name: str
    status: Literal["absent", "detected", "unqueryable"]
    detail: str


@dataclass
class LoadedInfo:
    """Verified state of a loaded model on a serving backend."""

    model_key: str
    loaded_ctx: int | None = None
    fingerprint_sha256: str | None = None
    engine: str = ""
    engine_version: str = ""
    backend_version: str = ""
    gpu_info: str = ""
    offload_layers: int | None = None
    gpu_layers_total: int | None = None
    free_vram_gb: float | None = None
    warnings: list[str] = field(default_factory=list)
    operational_checks: list[OperationalCheck] = field(default_factory=list)
    remote: bool = False


@runtime_checkable
class Backend(Protocol):
    """Protocol implemented by every serving backend."""

    def managed(self, model: ModelSpec) -> bool:
        """Return True if this backend starts/loads `model` locally during prepare()."""
        ...

    def launcher_available(self, model: ModelSpec) -> bool:
        """Return True when a managed backend can launch its local service."""
        ...

    def prepare(self, model: ModelSpec) -> None:
        """Load/start the model or emit operator steps for remote/verify-only backends."""
        ...

    def verify(self, model: ModelSpec) -> LoadedInfo:
        """Verify the expected model and context length are loaded."""
        ...

    def env_info(self) -> dict[str, Any]:
        """Return backend/engine environment metadata."""
        ...

    def teardown(self, model: ModelSpec) -> None:
        """Unload or stop any backend process started by this harness."""
        ...


def auth_headers(model: ModelSpec) -> dict[str, str]:
    """Return Authorization header if `api_key_env` is configured and set."""
    if model.serving.api_key_env:
        token = os.environ.get(model.serving.api_key_env, "")
        if token:
            return {"Authorization": f"Bearer {token}"}
    return {}


def is_loopback_endpoint(endpoint: str) -> bool:
    """Return True when endpoint points to localhost / 127.0.0.1 / ::1."""
    host = (urlparse(endpoint).hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1"}
