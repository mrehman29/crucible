"""LM Studio backend (local via `lms` CLI, remote via verify-only HTTP)."""

from __future__ import annotations

import shutil
import subprocess
from typing import Any
from urllib.parse import urlparse

import httpx

from crucible.backends.base import (
    BackendError,
    LoadedInfo,
    OperationalCheck,
    auth_headers,
    is_loopback_endpoint,
)
from crucible.registry import register_backend
from crucible.schema import ModelSpec
from crucible.security import is_private_endpoint


def _root_url(endpoint: str) -> str:
    parsed = urlparse(endpoint)
    return f"{parsed.scheme}://{parsed.netloc}"


@register_backend("lmstudio")
class LMStudioBackend:
    """LM Studio backend supporting local `lms` management and remote verification."""

    def __init__(
        self,
        *,
        remote: bool | None = None,
        transport: httpx.BaseTransport | None = None,
        lms_bin: str = "lms",
    ) -> None:
        self._remote_override = remote
        self._transport = transport
        self._lms_bin = lms_bin
        self._last_env: dict[str, Any] = {
            "backend": "lmstudio",
            "backend_version": "",
            "engine": "llama.cpp",
            "engine_version": "",
            "remote": False,
        }

    def is_remote(self, model: ModelSpec) -> bool:
        if self._remote_override is not None:
            return self._remote_override
        return not is_loopback_endpoint(model.serving.endpoint)

    def managed(self, model: ModelSpec) -> bool:
        return not self.is_remote(model)

    def launcher_available(self, model: ModelSpec) -> bool:
        if not self.managed(model):
            return True
        self._check_lms_cli()
        return True

    def operator_steps(self, model: ModelSpec) -> list[str]:
        return [
            f"1. In LM Studio on {urlparse(model.serving.endpoint).hostname or 'remote host'}, "
            f"unload any currently loaded model.",
            f"2. Load {model.serving.server_model_key!r} with context length "
            f"{model.serving.ctx_len} and max GPU offload.",
            "3. Ensure JIT loading is OFF, auto-unload / idle TTL is OFF, "
            "and parallel requests = 1.",
        ]

    def _check_lms_cli(self) -> str:
        lms_path = shutil.which(self._lms_bin)
        if not lms_path:
            raise BackendError(
                "LM Studio CLI `lms` not found in PATH. Install LM Studio CLI or "
                "configure a remote/verify-only endpoint."
            )
        proc = subprocess.run(
            [lms_path, "load", "--help"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        help_text = (proc.stdout or "") + "\n" + (proc.stderr or "")
        for flag in ("--context-length", "--gpu"):
            if flag not in help_text:
                raise BackendError(
                    f"`lms load --help` is missing expected flag {flag!r}. "
                    "Upgrade LM Studio CLI or verify flags manually."
                )
        return lms_path

    def prepare(self, model: ModelSpec) -> None:
        if self.is_remote(model):
            return None

        lms_path = self._check_lms_cli()
        subprocess.run([lms_path, "unload", "--all"], check=False, capture_output=True, timeout=30)
        load_cmd = [
            lms_path,
            "load",
            model.serving.server_model_key,
            "--context-length",
            str(model.serving.ctx_len),
            "--gpu",
            "max",
        ]
        proc = subprocess.run(load_cmd, capture_output=True, text=True, timeout=180, check=False)
        if proc.returncode != 0:
            raise BackendError(
                f"Failed to load {model.serving.server_model_key!r} via `lms load`: "
                f"{(proc.stderr or proc.stdout).strip()}"
            )
        return None

    def verify(self, model: ModelSpec) -> LoadedInfo:
        remote = self.is_remote(model)
        warnings: list[str] = []
        if not remote and not is_private_endpoint(model.serving.endpoint):
            warnings.append(
                f"Local backend endpoint {model.serving.endpoint} is not on a private/loopback IP"
            )

        v1_url = f"{model.serving.endpoint.rstrip('/')}/models"
        v0_url = f"{_root_url(model.serving.endpoint)}/api/v0/models"
        headers = auth_headers(model)

        try:
            with httpx.Client(timeout=15.0, transport=self._transport) as client:
                v1_resp = client.get(v1_url, headers=headers)
                v1_resp.raise_for_status()
                v1_data = v1_resp.json()

                v0_data: dict[str, Any] | None = None
                try:
                    v0_resp = client.get(v0_url, headers=headers)
                    if v0_resp.status_code == 200:
                        v0_data = v0_resp.json()
                except httpx.HTTPError:
                    v0_data = None
        except httpx.HTTPError as exc:
            steps = "; ".join(self.operator_steps(model))
            raise BackendError(
                f"LM Studio endpoint unreachable at {v1_url}: {exc}. Next steps: {steps}"
            ) from exc

        v1_models = v1_data.get("data") or []
        v1_ids = [str(m.get("id", "")) for m in v1_models if isinstance(m, dict)]
        if model.serving.server_model_key not in v1_ids:
            steps = " ".join(self.operator_steps(model))
            raise BackendError(
                f"Wrong or missing model at {v1_url}: expected {model.serving.server_model_key!r}, "
                f"found {v1_ids or ['<none>']}. {steps}"
            )

        v1_match = next(
            (
                m
                for m in v1_models
                if isinstance(m, dict) and m.get("id") == model.serving.server_model_key
            ),
            {},
        )
        v0_match: dict[str, Any] = {}
        if isinstance(v0_data, dict):
            for item in v0_data.get("data") or []:
                if isinstance(item, dict) and item.get("id") == model.serving.server_model_key:
                    v0_match = item
                    break
            if not v0_match or v0_match.get("state") != "loaded":
                steps = " ".join(self.operator_steps(model))
                raise BackendError(
                    f"Model {model.serving.server_model_key!r} is not loaded in LM Studio "
                    f"(state={v0_match.get('state', 'not_loaded')!r}). {steps}"
                )

        raw_ctx = v0_match.get("loaded_context_length") or v1_match.get("context_length")
        loaded_ctx: int | None = int(raw_ctx) if raw_ctx is not None else None
        if loaded_ctx is None:
            warnings.append("unverified_ctx: loaded_context_length not reported by endpoint")
        elif loaded_ctx < model.serving.ctx_len:
            raise BackendError(
                f"Loaded context length {loaded_ctx} < required {model.serving.ctx_len} "
                f"for {model.serving.server_model_key!r}. "
                f"Reload with --context-length {model.serving.ctx_len}."
            )

        free_vram = v0_match.get("free_vram_gb")
        if free_vram is not None:
            free_vram_f = float(free_vram)
            if free_vram_f <= 0.0:
                raise BackendError(
                    f"Insufficient free VRAM reported ({free_vram_f} GB) "
                    f"for {model.serving.server_model_key!r}"
                )
            if free_vram_f < 2.0:
                warnings.append(f"Low free VRAM reported: {free_vram_f:.2f} GB")
        else:
            free_vram_f = None

        offload_layers = int(v0_match["offload_layers"]) if "offload_layers" in v0_match else None
        gpu_layers_total = (
            int(v0_match["gpu_layers_total"]) if "gpu_layers_total" in v0_match else None
        )
        if offload_layers is not None and offload_layers > 0:
            warnings.append(
                f"CPU offload active: {offload_layers} layer(s) offloaded"
                + (f" of {gpu_layers_total}" if gpu_layers_total is not None else "")
            )

        op_checks = self._evaluate_operational_checks(v0_match)
        for chk in op_checks:
            if chk.status == "detected":
                warnings.append(f"{chk.name}: {chk.detail}")

        engine = str(v0_match.get("engine") or model.serving.engine)
        engine_version = str(v0_match.get("engine_version") or "")
        self._last_env = {
            "backend": "lmstudio",
            "backend_version": str(v0_match.get("backend_version") or ""),
            "engine": engine,
            "engine_version": engine_version,
            "remote": remote,
            "offload_layers": offload_layers,
        }
        return LoadedInfo(
            model_key=model.serving.server_model_key,
            loaded_ctx=loaded_ctx,
            fingerprint_sha256=model.artifact.sha256,
            engine=engine,
            engine_version=engine_version,
            backend_version=str(v0_match.get("backend_version") or ""),
            offload_layers=offload_layers,
            gpu_layers_total=gpu_layers_total,
            free_vram_gb=free_vram_f,
            warnings=warnings,
            operational_checks=op_checks,
            remote=remote,
        )

    def _evaluate_operational_checks(self, v0_match: dict[str, Any]) -> list[OperationalCheck]:
        checks: list[OperationalCheck] = []
        if not v0_match:
            for name in ("jit_loading", "auto_unload", "parallel_requests"):
                checks.append(
                    OperationalCheck(
                        name=name,
                        status="unqueryable",
                        detail="/api/v0/models not exposed; verify manually in LM Studio UI",
                    )
                )
            return checks

        if "jit_loading" in v0_match:
            jit_on = bool(v0_match["jit_loading"])
            checks.append(
                OperationalCheck(
                    name="jit_loading",
                    status="detected" if jit_on else "absent",
                    detail="JIT loading is enabled; disable it for reproducible runs"
                    if jit_on
                    else "JIT loading disabled",
                )
            )
        else:
            checks.append(
                OperationalCheck(
                    name="jit_loading",
                    status="unqueryable",
                    detail="jit_loading field not reported by endpoint",
                )
            )

        if "auto_unload" in v0_match:
            ttl_on = bool(v0_match["auto_unload"])
            checks.append(
                OperationalCheck(
                    name="auto_unload",
                    status="detected" if ttl_on else "absent",
                    detail="Auto-unload / idle TTL is enabled; disable it for long runs"
                    if ttl_on
                    else "Auto-unload disabled",
                )
            )
        else:
            checks.append(
                OperationalCheck(
                    name="auto_unload",
                    status="unqueryable",
                    detail="auto_unload field not reported by endpoint",
                )
            )

        if "parallel_requests" in v0_match:
            par = int(v0_match["parallel_requests"])
            checks.append(
                OperationalCheck(
                    name="parallel_requests",
                    status="detected" if par > 1 else "absent",
                    detail=f"parallel_requests={par} (>1); set to 1 for fair latency/VRAM"
                    if par > 1
                    else "parallel_requests=1",
                )
            )
        else:
            checks.append(
                OperationalCheck(
                    name="parallel_requests",
                    status="unqueryable",
                    detail="parallel_requests field not reported by endpoint",
                )
            )
        return checks

    def env_info(self) -> dict[str, Any]:
        return dict(self._last_env)

    def teardown(self, model: ModelSpec) -> None:
        if self.is_remote(model):
            return None
        lms_path = shutil.which(self._lms_bin)
        if lms_path:
            subprocess.run(
                [lms_path, "unload", "--all"],
                check=False,
                capture_output=True,
                timeout=30,
            )
        return None
