"""vLLM (`vllm serve`) managed subprocess backend."""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import IO, Any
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


@register_backend("vllm")
class VLLMBackend:
    """Starts and verifies `vllm serve` for safetensors/AWQ/GPTQ models."""

    def __init__(
        self,
        *,
        vllm_bin: str = "vllm",
        transport: httpx.BaseTransport | None = None,
        log_path: Path | None = None,
    ) -> None:
        self._vllm_bin = vllm_bin
        self._transport = transport
        self._log_path = log_path
        self._log_fh: IO[str] | None = None
        self._proc: subprocess.Popen[str] | None = None
        self._pid_path: Path | None = None
        self._last_env: dict[str, Any] = {
            "backend": "vllm",
            "backend_version": "",
            "engine": "vllm",
            "engine_version": "",
            "remote": False,
        }

    def managed(self, model: ModelSpec) -> bool:
        return is_loopback_endpoint(model.serving.endpoint)

    def launcher_available(self, model: ModelSpec) -> bool:
        if not self.managed(model):
            return True
        return shutil.which(self._vllm_bin) is not None

    def prepare(self, model: ModelSpec) -> None:
        if not is_loopback_endpoint(model.serving.endpoint):
            return None

        bin_path = shutil.which(self._vllm_bin)
        if not bin_path:
            raise BackendError(
                f"{self._vllm_bin!r} not found in PATH. Install vLLM or point "
                "endpoint to a running vLLM server."
            )

        parsed = urlparse(model.serving.endpoint)
        port = str(parsed.port or 8000)
        host = parsed.hostname or "127.0.0.1"
        health_url = f"{parsed.scheme}://{parsed.netloc}/health"
        try:
            with httpx.Client(timeout=1.0, transport=self._transport) as client:
                client.get(health_url)
        except httpx.HTTPError:
            pass
        else:
            pid = "unknown"
            pid_path = getattr(self, "_pid_path", None)
            if pid_path is not None:
                with contextlib.suppress(OSError):
                    pid = pid_path.read_text(encoding="utf-8").strip() or "unknown"
            raise BackendError(
                f"Refusing to start vLLM: {health_url} is already serving; "
                f"pid={pid}; stop the existing server first."
            )
        cmd = [
            bin_path,
            "serve",
            model.serving.server_model_key,
            "--max-model-len",
            str(model.serving.ctx_len),
            "--host",
            host,
            "--port",
            port,
        ]
        if self._log_path is not None:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log_fh = self._log_path.open("a", encoding="utf-8")
        else:
            fd, tmp_name = tempfile.mkstemp(prefix="crucible-vllm-", suffix=".log")
            self._log_fh = os.fdopen(fd, "a", encoding="utf-8")
            self._log_path = Path(tmp_name)

        self._proc = subprocess.Popen(
            cmd,
            stdout=self._log_fh,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        pid_path = self._pid_path
        if pid_path is not None:
            pid_path.write_text(f"{self._proc.pid}\n", encoding="utf-8")
        deadline = time.monotonic() + 120.0
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                log_tail = ""
                if self._log_path and self._log_path.exists():
                    log_tail = self._log_path.read_text(encoding="utf-8", errors="replace")[-500:]
                raise BackendError(f"vllm serve exited prematurely: {log_tail.strip()}")
            try:
                with httpx.Client(timeout=2.0, transport=self._transport) as client:
                    resp = client.get(health_url)
                    if resp.status_code == 200:
                        return None
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        self.teardown(model)
        raise BackendError(f"vllm serve did not become healthy at {health_url} within 120s")

    def verify(self, model: ModelSpec) -> LoadedInfo:
        url = f"{model.serving.endpoint.rstrip('/')}/models"
        headers = auth_headers(model)
        try:
            with httpx.Client(timeout=15.0, transport=self._transport) as client:
                resp = client.get(url, headers=headers)
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPError as exc:
            raise BackendError(f"vLLM endpoint unreachable at {url}: {exc}") from exc

        models = data.get("data") or []
        ids = [str(m.get("id", "")) for m in models if isinstance(m, dict)]
        if model.serving.server_model_key not in ids:
            raise BackendError(
                f"Expected model {model.serving.server_model_key!r} not in {ids or ['<none>']}"
            )
        matched = next(
            (
                m
                for m in models
                if isinstance(m, dict) and m.get("id") == model.serving.server_model_key
            ),
            {},
        )
        raw_ctx = matched.get("max_model_len") or matched.get("context_length")
        loaded_ctx: int | None = int(raw_ctx) if raw_ctx is not None else None
        warnings: list[str] = []
        if loaded_ctx is None:
            warnings.append("unverified_ctx: vLLM /v1/models max_model_len not reported")
        elif loaded_ctx < model.serving.ctx_len:
            raise BackendError(
                f"Loaded context length {loaded_ctx} < required {model.serving.ctx_len} "
                f"for {model.serving.server_model_key!r}"
            )
        remote = not is_loopback_endpoint(model.serving.endpoint)
        self._last_env = {
            "backend": "vllm",
            "backend_version": "",
            "engine": "vllm",
            "engine_version": "",
            "remote": remote,
        }
        return LoadedInfo(
            model_key=model.serving.server_model_key,
            loaded_ctx=loaded_ctx,
            fingerprint_sha256=model.artifact.sha256,
            engine="vllm",
            warnings=warnings,
            remote=remote,
        )

    def env_info(self) -> dict[str, Any]:
        return dict(self._last_env)

    def teardown(self, model: ModelSpec) -> None:
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None
        if self._log_fh is not None:
            with contextlib.suppress(OSError):
                self._log_fh.close()
            self._log_fh = None
