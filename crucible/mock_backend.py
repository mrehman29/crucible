"""In-process and standalone mock OpenAI-compatible backend for testing and CI."""

from __future__ import annotations

import asyncio
import json
import re
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse


@dataclass
class MockBackendConfig:
    """Configuration for the mock OpenAI-compatible server."""

    model_id: str = "mock-model-a"
    ctx_len: int = 8192
    reasoning_mode: Literal["reasoning_content", "think_tags", "none"] = "reasoning_content"
    ttft_s: float = 0.0
    latency_s: float = 0.0
    canned_response: str | None = None
    canned_reasoning: str = "Thinking step by step."
    tool_calls_sequence: list[list[dict[str, Any]]] = field(default_factory=list)
    fail_first_n: int = 0
    fail_status: int = 500
    jit_loading: bool = False
    auto_unload: bool = False
    parallel_requests: int = 1
    free_vram_gb: float = 24.0
    offload_layers: int = 0
    gpu_layers_total: int = 32
    engine: str = "mock-engine"
    engine_version: str = "1.0.0"
    backend_version: str = "0.1.0"


def _compute_answer(messages: list[dict[str, Any]], config: MockBackendConfig) -> str:
    if config.canned_response is not None:
        return config.canned_response
    last_user = ""
    for msg in reversed(messages):
        if msg.get("role") == "user":
            last_user = str(msg.get("content", ""))
            break
    # Deterministic arithmetic helper for _smoke_math tasks
    m = re.search(r"(-?\d+)\s*\+\s*(-?\d+)", last_user)
    if m:
        return str(int(m.group(1)) + int(m.group(2)))
    return f"Mock response to: {last_user[:80]}"


def _thinking_requested(body: dict[str, Any], messages: list[dict[str, Any]]) -> bool:
    effort = body.get("reasoning_effort")
    if isinstance(effort, str):
        return effort.strip().lower() not in {"none", "off", "0", "false"}
    kwargs = body.get("chat_template_kwargs")
    if isinstance(kwargs, dict) and "enable_thinking" in kwargs:
        return bool(kwargs["enable_thinking"])
    for msg in messages:
        content = str(msg.get("content", ""))
        if "/no_think" in content:
            return False
        if "/think" in content:
            return True
    return True


def create_mock_app(config: MockBackendConfig | None = None) -> FastAPI:
    """Create a FastAPI app implementing OpenAI-compatible endpoints."""
    cfg = config or MockBackendConfig()
    state = {"request_count": 0, "tool_turn": 0, "failures_remaining": cfg.fail_first_n}
    app = FastAPI(title="Crucible Mock Backend", version="0.1.0")

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "model": cfg.model_id}

    @app.get("/v1/models")
    async def list_models() -> dict[str, Any]:
        return {
            "object": "list",
            "data": [
                {
                    "id": cfg.model_id,
                    "object": "model",
                    "owned_by": "crucible-mock",
                    "context_length": cfg.ctx_len,
                }
            ],
        }

    @app.get("/api/v0/models")
    async def lmstudio_v0_models() -> dict[str, Any]:
        return {
            "object": "list",
            "data": [
                {
                    "id": cfg.model_id,
                    "state": "loaded",
                    "max_context_length": cfg.ctx_len,
                    "loaded_context_length": cfg.ctx_len,
                    "engine": cfg.engine,
                    "engine_version": cfg.engine_version,
                    "offload_layers": cfg.offload_layers,
                    "gpu_layers_total": cfg.gpu_layers_total,
                    "free_vram_gb": cfg.free_vram_gb,
                    "jit_loading": cfg.jit_loading,
                    "auto_unload": cfg.auto_unload,
                    "parallel_requests": cfg.parallel_requests,
                }
            ],
        }

    @app.post("/v1/chat/completions", response_model=None)
    async def chat_completions(request: Request) -> JSONResponse | StreamingResponse:
        state["request_count"] += 1
        if state["failures_remaining"] > 0:
            state["failures_remaining"] -= 1
            raise HTTPException(status_code=cfg.fail_status, detail="Simulated transient error")

        body = await request.json()
        messages = body.get("messages", [])
        prompt_text = " ".join(str(m.get("content", "")) for m in messages)
        prompt_tokens = max(1, len(prompt_text) // 4 + len(messages) * 4)

        if prompt_tokens > cfg.ctx_len:
            return JSONResponse(
                status_code=400,
                content={
                    "error": {
                        "message": (
                            f"Context length exceeded: prompt_tokens={prompt_tokens} "
                            f"> ctx_len={cfg.ctx_len}"
                        ),
                        "type": "invalid_request_error",
                        "code": "context_length_exceeded",
                    }
                },
            )

        if cfg.ttft_s > 0:
            await asyncio.sleep(cfg.ttft_s)

        thinking_on = _thinking_requested(body, messages)
        tool_calls: list[dict[str, Any]] = []
        if cfg.tool_calls_sequence and state["tool_turn"] < len(cfg.tool_calls_sequence):
            tool_calls = cfg.tool_calls_sequence[state["tool_turn"]]
            state["tool_turn"] += 1

        answer = "" if tool_calls else _compute_answer(messages, cfg)
        reasoning_text: str | None = None
        if thinking_on and cfg.reasoning_mode != "none" and not tool_calls:
            if cfg.reasoning_mode == "reasoning_content":
                reasoning_text = cfg.canned_reasoning
            elif cfg.reasoning_mode == "think_tags":
                answer = f"<think>{cfg.canned_reasoning}</think>\n{answer}"

        completion_tokens = max(1, (len(answer) + len(reasoning_text or "")) // 4)
        reasoning_tokens = max(0, len(reasoning_text or "") // 4)
        stats = {
            "tokens_per_second": 100.0,
            "time_to_first_token": cfg.ttft_s,
        }
        usage = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "completion_tokens_details": {"reasoning_tokens": reasoning_tokens},
        }
        finish_reason = "tool_calls" if tool_calls else "stop"

        if not body.get("stream", False):
            if cfg.latency_s > 0:
                await asyncio.sleep(cfg.latency_s)
            message: dict[str, Any] = {"role": "assistant", "content": answer}
            if reasoning_text is not None:
                message["reasoning_content"] = reasoning_text
            if tool_calls:
                message["tool_calls"] = tool_calls
            return JSONResponse(
                content={
                    "id": f"chatcmpl-mock-{state['request_count']}",
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": body.get("model", cfg.model_id),
                    "choices": [
                        {
                            "index": 0,
                            "message": message,
                            "finish_reason": finish_reason,
                        }
                    ],
                    "usage": usage,
                    "stats": stats,
                }
            )

        async def event_stream() -> Any:
            req_id = f"chatcmpl-mock-{state['request_count']}"
            model_name = body.get("model", cfg.model_id)
            if reasoning_text:
                chunk = {
                    "id": req_id,
                    "object": "chat.completion.chunk",
                    "model": model_name,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"role": "assistant", "reasoning_content": reasoning_text},
                            "finish_reason": None,
                        }
                    ],
                }
                yield f"data: {json.dumps(chunk)}\n\n"
            if tool_calls:
                chunk = {
                    "id": req_id,
                    "object": "chat.completion.chunk",
                    "model": model_name,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"role": "assistant", "tool_calls": tool_calls},
                            "finish_reason": None,
                        }
                    ],
                }
                yield f"data: {json.dumps(chunk)}\n\n"
            elif answer:
                chunk = {
                    "id": req_id,
                    "object": "chat.completion.chunk",
                    "model": model_name,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"role": "assistant", "content": answer},
                            "finish_reason": None,
                        }
                    ],
                }
                yield f"data: {json.dumps(chunk)}\n\n"

            if cfg.latency_s > 0:
                await asyncio.sleep(cfg.latency_s)

            final_chunk: dict[str, Any] = {
                "id": req_id,
                "object": "chat.completion.chunk",
                "model": model_name,
                "choices": [{"index": 0, "delta": {}, "finish_reason": finish_reason}],
                "usage": usage,
                "stats": stats,
            }
            yield f"data: {json.dumps(final_chunk)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    app.state.mock_config = cfg
    app.state.mock_state = state
    return app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class MockServerThread:
    """Context manager running the mock backend in a background uvicorn thread."""

    def __init__(
        self,
        config: MockBackendConfig | None = None,
        host: str = "127.0.0.1",
        port: int = 0,
    ) -> None:
        self.config = config or MockBackendConfig()
        self.host = host
        self.port = port if port > 0 else _find_free_port()
        self.app = create_mock_app(self.config)
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}/v1"

    def start(self) -> MockServerThread:
        uv_config = uvicorn.Config(
            self.app,
            host=self.host,
            port=self.port,
            log_level="warning",
        )
        self._server = uvicorn.Server(uv_config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                if sock.connect_ex((self.host, self.port)) == 0:
                    return self
            time.sleep(0.05)
        raise RuntimeError(f"Mock server failed to start on {self.host}:{self.port}")

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=5.0)

    def __enter__(self) -> MockServerThread:
        return self.start()

    def __exit__(self, *args: Any) -> None:
        self.stop()
