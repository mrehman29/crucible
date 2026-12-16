"""Tests for crucible/client.py against MockServerThread."""

from __future__ import annotations

from pathlib import Path

from crucible.client import OpenAIClient
from crucible.config import load_model_spec
from crucible.mock_backend import MockBackendConfig, MockServerThread
from crucible.schema import Completion

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_chat_loop_converts_tool_executor_exception_to_tool_message() -> None:
    model = load_model_spec(REPO_ROOT / "models" / "_mock-a.yaml")
    client = OpenAIClient()
    seen_messages: list[list[dict]] = []
    calls = iter(
        [
            Completion(
                text="",
                tool_calls=[
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {"name": "missing", "arguments": "{}"},
                    }
                ],
            ),
            Completion(text="finished"),
        ]
    )

    def _complete(*args, **kwargs):
        seen_messages.append(args[1])
        return next(calls)

    client.complete = _complete  # type: ignore[method-assign]
    result = client.chat_loop(
        model,
        [{"role": "user", "content": "use a tool"}],
        [{"type": "function"}],
        lambda name, args: (_ for _ in ()).throw(RuntimeError("SECRET-LOOKING-MESSAGE")),
        max_turns=2,
    )
    assert result.error is None
    assert any("tool_error" in str(message.get("content")) for message in result.messages)
    assert "SECRET-LOOKING-MESSAGE" not in str(seen_messages[1])
    assert "SECRET-LOOKING-MESSAGE" in str(result.raw_response)


def test_client_streaming_ttft_reasoning_and_stats() -> None:
    cfg = MockBackendConfig(
        model_id="mock-model-a",
        reasoning_mode="reasoning_content",
        ttft_s=0.01,
        canned_response="42",
        canned_reasoning="add 20 and 22",
    )
    with MockServerThread(cfg) as srv:
        model = load_model_spec(
            REPO_ROOT / "models" / "_mock-a.yaml",
            environ={"CRUCIBLE_MOCK_ENDPOINT": srv.base_url},
        )
        client = OpenAIClient(retry_delays=(0.01, 0.02))
        comp = client.complete(
            model,
            [{"role": "user", "content": "Compute 20 + 22"}],
            thinking=True,
            seed=1,
        )
        assert comp.error is None
        assert comp.text == "42"
        assert comp.reasoning == "add 20 and 22"
        assert comp.reasoning_source == "reasoning_content"
        assert comp.prompt_tokens > 0
        assert comp.completion_tokens > 0
        assert comp.ttft_s >= 0.0
        assert comp.latency_s >= comp.ttft_s
        assert comp.server_stats is not None
        assert comp.server_stats["tok_per_s"] == 100.0


def test_client_retries_500_then_succeeds() -> None:
    cfg = MockBackendConfig(
        model_id="mock-model-a",
        fail_first_n=2,
        fail_status=500,
        canned_response="ok",
    )
    with MockServerThread(cfg) as srv:
        model = load_model_spec(
            REPO_ROOT / "models" / "_mock-a.yaml",
            environ={"CRUCIBLE_MOCK_ENDPOINT": srv.base_url},
        )
        client = OpenAIClient(retry_delays=(0.01, 0.01, 0.01))
        comp = client.complete(model, [{"role": "user", "content": "hi"}], thinking=False)
        assert comp.error is None
        assert comp.text == "ok"


def test_client_context_overflow() -> None:
    cfg = MockBackendConfig(model_id="mock-model-a", ctx_len=16)
    with MockServerThread(cfg) as srv:
        model = load_model_spec(
            REPO_ROOT / "models" / "_mock-a.yaml",
            environ={"CRUCIBLE_MOCK_ENDPOINT": srv.base_url},
        )
        client = OpenAIClient(retry_delays=(0.01,))
        comp = client.complete(
            model,
            [{"role": "user", "content": "x " * 200}],
            thinking=False,
        )
        assert comp.error == "context_overflow"


def test_client_chat_loop_and_tool_loop_limit() -> None:
    tool_calls = [
        [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "add", "arguments": '{"a": 2, "b": 3}'},
            }
        ],
    ]
    cfg = MockBackendConfig(
        model_id="mock-model-a",
        tool_calls_sequence=tool_calls,
        canned_response="5",
    )
    with MockServerThread(cfg) as srv:
        model = load_model_spec(
            REPO_ROOT / "models" / "_mock-a.yaml",
            environ={"CRUCIBLE_MOCK_ENDPOINT": srv.base_url},
        )
        client = OpenAIClient(retry_delays=(0.01,))
        comp = client.chat_loop(
            model,
            [{"role": "user", "content": "add 2 and 3"}],
            tools=[{"type": "function", "function": {"name": "add", "parameters": {}}}],
            tool_executor=lambda name, args: str(args["a"] + args["b"]),
            max_turns=4,
            thinking=False,
        )
        assert comp.error is None
        assert comp.text == "5"
        assert any(m.get("role") == "tool" for m in comp.messages)

    # Exceed max_turns
    cfg2 = MockBackendConfig(
        model_id="mock-model-a",
        tool_calls_sequence=[
            [{"id": "c1", "type": "function", "function": {"name": "noop", "arguments": "{}"}}],
            [{"id": "c2", "type": "function", "function": {"name": "noop", "arguments": "{}"}}],
        ],
    )
    with MockServerThread(cfg2) as srv2:
        model2 = load_model_spec(
            REPO_ROOT / "models" / "_mock-a.yaml",
            environ={"CRUCIBLE_MOCK_ENDPOINT": srv2.base_url},
        )
        client2 = OpenAIClient(retry_delays=(0.01,))
        comp2 = client2.chat_loop(
            model2,
            [{"role": "user", "content": "loop"}],
            tools=[],
            tool_executor=lambda name, args: "ok",
            max_turns=2,
            thinking=False,
        )
        assert comp2.error == "tool_loop_limit"


def test_client_silent_truncation_detected() -> None:
    cfg = MockBackendConfig(model_id="mock-model-a", canned_response="ok")
    with MockServerThread(cfg) as srv:
        model = load_model_spec(
            REPO_ROOT / "models" / "_mock-a.yaml",
            environ={"CRUCIBLE_MOCK_ENDPOINT": srv.base_url},
        )
        client = OpenAIClient(retry_delays=(0.01,))
        comp = client.complete(
            model,
            [{"role": "user", "content": "short"}],
            thinking=False,
            expected_prompt_tokens=1000,
        )
        assert comp.error == "context_overflow"


def test_client_wall_clock_timeout_while_streaming() -> None:
    import time as _time

    import httpx

    def _slow_stream(request: httpx.Request) -> httpx.Response:
        def _gen():  # type: ignore[no-untyped-def]
            yield b'data: {"choices":[{"index":0,"delta":{"content":"a"}}]}\n\n'
            _time.sleep(1.2)
            yield b'data: {"choices":[{"index":0,"delta":{"content":"b"}}]}\n\n'
            yield b"data: [DONE]\n\n"

        return httpx.Response(200, content=_gen(), headers={"content-type": "text/event-stream"})

    model = load_model_spec(REPO_ROOT / "models" / "_mock-a.yaml")
    model = model.model_copy(update={"serving": model.serving.model_copy(update={"timeout_s": 1})})
    client = OpenAIClient(retry_delays=(), transport=httpx.MockTransport(_slow_stream))
    comp = client.complete(model, [{"role": "user", "content": "hi"}], thinking=False)
    assert comp.error == "timeout"


def test_client_reasoning_effort_toggle_transport_and_rejection() -> None:
    import json as _json

    import httpx
    from crucible.schema import ReasoningSpec

    cfg = MockBackendConfig(
        model_id="mock-model-a",
        reasoning_mode="reasoning_content",
        canned_response="42",
        canned_reasoning="step-by-step",
    )
    effort_spec = ReasoningSpec(
        supports_thinking=True,
        toggle="reasoning_effort",
        on={},
        off={"reasoning_effort": "none"},
        output="auto",
    )
    with MockServerThread(cfg) as srv:
        model = load_model_spec(
            REPO_ROOT / "models" / "_mock-a.yaml",
            environ={"CRUCIBLE_MOCK_ENDPOINT": srv.base_url},
        ).model_copy(update={"reasoning": effort_spec})
        client = OpenAIClient(retry_delays=(0.01,))

        comp_on = client.complete(model, [{"role": "user", "content": "hi"}], thinking=True)
        assert comp_on.error is None
        assert comp_on.text == "42"
        assert comp_on.reasoning == "step-by-step"
        assert comp_on.reasoning_source == "reasoning_content"

        comp_off = client.complete(model, [{"role": "user", "content": "hi"}], thinking=False)
        assert comp_off.error is None
        assert comp_off.text == "42"
        assert comp_off.reasoning is None
        assert comp_off.reasoning_source == "none"

    captured_bodies: list[dict] = []

    def _inspect_and_reject(request: httpx.Request) -> httpx.Response:
        body = _json.loads(request.content.decode("utf-8"))
        captured_bodies.append(body)
        if body.get("reasoning_effort") == "unsupported":
            return httpx.Response(400, json={"error": {"message": "invalid reasoning_effort"}})
        sse = (
            b'data: {"choices":[{"index":0,"delta":{"content":"ok"},"finish_reason":"stop"}],'
            b'"usage":{"prompt_tokens":3,"completion_tokens":1}}\n\ndata: [DONE]\n\n'
        )
        return httpx.Response(200, content=sse, headers={"content-type": "text/event-stream"})

    base_model = load_model_spec(REPO_ROOT / "models" / "_mock-a.yaml").model_copy(
        update={"reasoning": effort_spec}
    )
    transport_client = OpenAIClient(
        retry_delays=(), transport=httpx.MockTransport(_inspect_and_reject)
    )
    ok_on = transport_client.complete(
        base_model, [{"role": "user", "content": "hi"}], thinking=True
    )
    assert ok_on.error is None
    assert "reasoning_effort" not in captured_bodies[0]

    ok_off = transport_client.complete(
        base_model, [{"role": "user", "content": "hi"}], thinking=False
    )
    assert ok_off.error is None
    assert captured_bodies[1]["reasoning_effort"] == "none"

    bad_model = base_model.model_copy(
        update={
            "reasoning": effort_spec.model_copy(update={"off": {"reasoning_effort": "unsupported"}})
        }
    )
    rejected = transport_client.complete(
        bad_model, [{"role": "user", "content": "hi"}], thinking=False
    )
    assert rejected.error == "api_error"
