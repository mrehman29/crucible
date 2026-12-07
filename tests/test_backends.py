"""Tests for crucible/backends/* (LM Studio, OpenAI-compat, Ollama, etc.)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import httpx
import pytest
from crucible.backends.base import BackendError
from crucible.backends.lmstudio import LMStudioBackend
from crucible.backends.ollama import OllamaBackend
from crucible.backends.openai_compat import OpenAICompatBackend
from crucible.config import load_model_spec
from crucible.mock_backend import MockBackendConfig, MockServerThread

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_openai_compat_verify_success_and_wrong_model() -> None:
    cfg = MockBackendConfig(model_id="mock-model-a", ctx_len=8192)
    with MockServerThread(cfg) as srv:
        model = load_model_spec(
            REPO_ROOT / "models" / "_mock-a.yaml",
            environ={"CRUCIBLE_MOCK_ENDPOINT": srv.base_url},
        )
        backend = OpenAICompatBackend()
        info = backend.verify(model)
        assert info.model_key == "mock-model-a"
        assert info.loaded_ctx == 8192

        wrong = model.model_copy(
            update={"serving": model.serving.model_copy(update={"server_model_key": "other-model"})}
        )
        with pytest.raises(BackendError, match="not found"):
            backend.verify(wrong)


def test_lmstudio_remote_verify_with_v0_models_and_operational_checks() -> None:
    cfg = MockBackendConfig(
        model_id="mock-model-a",
        ctx_len=8192,
        jit_loading=True,
        auto_unload=False,
        parallel_requests=2,
        offload_layers=4,
        gpu_layers_total=32,
        free_vram_gb=12.5,
    )
    with MockServerThread(cfg) as srv:
        model = load_model_spec(
            REPO_ROOT / "models" / "_mock-a.yaml",
            environ={"CRUCIBLE_MOCK_ENDPOINT": srv.base_url},
        )
        backend = LMStudioBackend(remote=True)
        info = backend.verify(model)
        assert info.remote is True
        assert info.offload_layers == 4
        assert info.free_vram_gb == 12.5
        statuses = {c.name: c.status for c in info.operational_checks}
        assert statuses == {
            "jit_loading": "detected",
            "auto_unload": "absent",
            "parallel_requests": "detected",
        }
        assert any("CPU offload active" in w for w in info.warnings)


def test_lmstudio_unqueryable_when_v0_absent() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            return httpx.Response(
                200,
                json={"data": [{"id": "mock-model-a", "context_length": 8192}]},
            )
        return httpx.Response(404, json={"error": "not found"})

    transport = httpx.MockTransport(_handler)
    model = load_model_spec(
        REPO_ROOT / "models" / "_mock-a.yaml",
        environ={"CRUCIBLE_MOCK_ENDPOINT": "http://10.0.0.5:1234/v1"},
    )
    backend = LMStudioBackend(remote=True, transport=transport)
    info = backend.verify(model)
    assert all(c.status == "unqueryable" for c in info.operational_checks)


def test_lmstudio_refuses_zero_free_vram() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "mock-model-a"}]})
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "mock-model-a",
                        "state": "loaded",
                        "loaded_context_length": 8192,
                        "free_vram_gb": 0.0,
                    }
                ]
            },
        )

    model = load_model_spec(REPO_ROOT / "models" / "_mock-a.yaml")
    backend = LMStudioBackend(remote=True, transport=httpx.MockTransport(_handler))
    with pytest.raises(BackendError, match="Insufficient free VRAM"):
        backend.verify(model)


def test_lmstudio_local_checks_lms_help_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/lms")

    def _bad_help(*args, **kwargs):  # type: ignore[no-untyped-def]
        return subprocess.CompletedProcess(args[0], 0, stdout="Usage: lms load", stderr="")

    monkeypatch.setattr("subprocess.run", _bad_help)
    model = load_model_spec(
        REPO_ROOT / "models" / "_mock-a.yaml",
        environ={"CRUCIBLE_MOCK_ENDPOINT": "http://127.0.0.1:1234/v1"},
    )
    backend = LMStudioBackend(remote=False)
    with pytest.raises(BackendError, match="missing expected flag"):
        backend.prepare(model)


def test_ollama_verify() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, text=json.dumps({"models": [{"name": "mock-model-a"}]}))
        if request.url.path == "/api/ps":
            return httpx.Response(200, text=json.dumps({"models": [{"name": "mock-model-a"}]}))
        return httpx.Response(404)

    model = load_model_spec(REPO_ROOT / "models" / "_mock-a.yaml")
    backend = OllamaBackend(transport=httpx.MockTransport(_handler))
    info = backend.verify(model)
    assert info.engine == "ollama"


def test_llamacpp_and_vllm_fake_server_binaries(tmp_path: Path) -> None:
    import os
    import socket
    import sys

    from crucible.backends.llamacpp import LlamaCppBackend
    from crucible.backends.vllm import VLLMBackend

    def _free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])

    fake_bin = tmp_path / "fake-server"
    fake_bin.write_text(
        f"""#!{sys.executable}
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

port = 0
for i, a in enumerate(sys.argv):
    if a == "--port" and i + 1 < len(sys.argv):
        port = int(sys.argv[i + 1])

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
        elif self.path == "/v1/models":
            self.send_response(200); self.end_headers()
            body = {{"data": [{{"id": "mock-model-a", "max_model_len": 8192}}]}}
            self.wfile.write(json.dumps(body).encode())
        elif self.path == "/props":
            self.send_response(200); self.end_headers()
            props = {{"default_generation_settings": {{"n_ctx": 8192}}}}
            self.wfile.write(json.dumps(props).encode())
        else:
            self.send_response(404); self.end_headers()
    def log_message(self, *args): pass

HTTPServer(("127.0.0.1", port), H).serve_forever()
""",
        encoding="utf-8",
    )
    os.chmod(fake_bin, 0o755)

    p1 = _free_port()
    m1 = load_model_spec(
        REPO_ROOT / "models" / "_mock-a.yaml",
        environ={"CRUCIBLE_MOCK_ENDPOINT": f"http://127.0.0.1:{p1}/v1"},
    )
    log1 = tmp_path / "llama.log"
    llama = LlamaCppBackend(server_bin=str(fake_bin), log_path=log1)
    llama.prepare(m1)
    try:
        info1 = llama.verify(m1)
        assert info1.loaded_ctx == 8192
        assert log1.exists()
    finally:
        llama.teardown(m1)

    p2 = _free_port()
    m2 = load_model_spec(
        REPO_ROOT / "models" / "_mock-a.yaml",
        environ={"CRUCIBLE_MOCK_ENDPOINT": f"http://127.0.0.1:{p2}/v1"},
    )
    log2 = tmp_path / "vllm.log"
    vllm = VLLMBackend(vllm_bin=str(fake_bin), log_path=log2)
    vllm.prepare(m2)
    try:
        info2 = vllm.verify(m2)
        assert info2.loaded_ctx == 8192
        assert log2.exists()
    finally:
        vllm.teardown(m2)
