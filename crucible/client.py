"""OpenAI-compatible streaming client with TTFT, retries, and multi-turn chat_loop."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from typing import Any

import httpx

from crucible.reasoning import apply_reasoning_toggle, extract_reasoning
from crucible.schema import Completion, ErrorType, ModelSpec


def build_sampling_dict(
    model: ModelSpec,
    thinking: bool,
    seed: int | None = None,
) -> dict[str, Any]:
    """Build explicit sampling parameters from `ModelSpec.sampling`."""
    params = (
        model.sampling.thinking_off
        if (not thinking and model.sampling.thinking_off is not None)
        else model.sampling.default
    )
    out: dict[str, Any] = {
        "temperature": params.temperature,
        "top_p": params.top_p,
        "top_k": params.top_k,
        "min_p": params.min_p,
    }
    if params.max_tokens is not None:
        out["max_tokens"] = params.max_tokens
    if seed is not None:
        out["seed"] = seed
    return out


def _is_context_overflow_error(status_code: int, body_text: str) -> bool:
    if status_code != 400:
        return False
    lowered = body_text.lower()
    return any(
        token in lowered
        for token in (
            "context_length_exceeded",
            "context length",
            "maximum context",
            "too many tokens",
            "exceeds the context",
        )
    )


def _merge_tool_call_deltas(
    acc: dict[int, dict[str, Any]],
    deltas: list[dict[str, Any]],
) -> None:
    for pos, delta in enumerate(deltas):
        idx = int(delta.get("index", pos))
        entry = acc.setdefault(
            idx,
            {
                "id": "",
                "type": delta.get("type", "function"),
                "function": {"name": "", "arguments": ""},
            },
        )
        if delta.get("id"):
            entry["id"] = str(delta["id"])
        if delta.get("type"):
            entry["type"] = str(delta["type"])
        fn = delta.get("function") or {}
        if fn.get("name"):
            entry["function"]["name"] += str(fn["name"])
        if fn.get("arguments"):
            entry["function"]["arguments"] += str(fn["arguments"])


def _extract_server_stats(stats: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(stats, dict) or not stats:
        return None
    out: dict[str, Any] = {}
    if "time_to_first_token" in stats:
        out["ttft_s"] = float(stats["time_to_first_token"])
    elif "ttft_s" in stats:
        out["ttft_s"] = float(stats["ttft_s"])
    if "tokens_per_second" in stats:
        out["tok_per_s"] = float(stats["tokens_per_second"])
    elif "tok_per_s" in stats:
        out["tok_per_s"] = float(stats["tok_per_s"])
    return out or dict(stats)


class OpenAIClient:
    """Streaming OpenAI-compatible client with retries, TTFT, and tool loop."""

    def __init__(
        self,
        *,
        retry_delays: tuple[float, ...] = (1.0, 2.0, 4.0),
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.retry_delays = retry_delays
        self.transport = transport

    def _headers(self, model: ModelSpec) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if model.serving.api_key_env:
            key_val = os.environ.get(model.serving.api_key_env, "")
            if key_val:
                headers["Authorization"] = f"Bearer {key_val}"
        return headers

    def complete(
        self,
        model: ModelSpec,
        messages: list[dict[str, Any]],
        *,
        thinking: bool = True,
        seed: int | None = None,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, Any] | None = None,
        loaded_ctx: int | None = None,
        expected_prompt_tokens: int | None = None,
        truncation_tol: float = 0.1,
    ) -> Completion:
        """Send a single streaming chat-completion request with retries."""
        sampling = build_sampling_dict(model, thinking=thinking, seed=seed)
        payload: dict[str, Any] = {
            "model": model.serving.server_model_key,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
            **sampling,
        }
        if tools:
            payload["tools"] = tools
        if response_format:
            payload["response_format"] = response_format

        payload, final_messages = apply_reasoning_toggle(
            payload, messages, model.reasoning, thinking
        )
        payload["messages"] = final_messages

        url = f"{model.serving.endpoint.rstrip('/')}/chat/completions"
        headers = self._headers(model)
        timeout = httpx.Timeout(float(model.serving.timeout_s))
        ctx_limit = loaded_ctx or model.serving.ctx_len

        last_error: ErrorType = "api_error"
        last_detail = ""
        attempts = len(self.retry_delays) + 1

        with httpx.Client(timeout=timeout, transport=self.transport) as client:
            for attempt in range(attempts):
                start_t = time.monotonic()
                first_token_t: float | None = None
                content_parts: list[str] = []
                reasoning_parts: list[str] = []
                tool_acc: dict[int, dict[str, Any]] = {}
                finish_reason: str | None = None
                usage: dict[str, Any] = {}
                server_stats: dict[str, Any] | None = None

                try:
                    with client.stream("POST", url, json=payload, headers=headers) as resp:
                        if resp.status_code >= 400:
                            body_bytes = resp.read()
                            body_text = body_bytes.decode("utf-8", errors="replace")
                            if _is_context_overflow_error(resp.status_code, body_text):
                                return Completion(
                                    text="",
                                    messages=final_messages,
                                    error="context_overflow",
                                    latency_s=time.monotonic() - start_t,
                                    raw_response={"status": resp.status_code, "body": body_text},
                                )
                            if resp.status_code in {429} or resp.status_code >= 500:
                                last_error = "api_error"
                                last_detail = f"HTTP {resp.status_code}: {body_text[:200]}"
                                if attempt < len(self.retry_delays):
                                    time.sleep(self.retry_delays[attempt])
                                    continue
                                return Completion(
                                    text="",
                                    messages=final_messages,
                                    error="api_error",
                                    latency_s=time.monotonic() - start_t,
                                    raw_response={"status": resp.status_code, "body": last_detail},
                                )
                            return Completion(
                                text="",
                                messages=final_messages,
                                error="api_error",
                                latency_s=time.monotonic() - start_t,
                                raw_response={"status": resp.status_code, "body": body_text[:500]},
                            )

                        deadline = start_t + float(model.serving.timeout_s)
                        for raw_line in resp.iter_lines():
                            if time.monotonic() > deadline:
                                return Completion(
                                    text="".join(content_parts),
                                    messages=final_messages,
                                    error="timeout",
                                    latency_s=round(time.monotonic() - start_t, 6),
                                    raw_response={"error": "wall_clock_timeout"},
                                )
                            if not raw_line:
                                continue
                            line = raw_line.strip()
                            if not line.startswith("data:"):
                                continue
                            data_str = line[5:].strip()
                            if data_str == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data_str)
                            except json.JSONDecodeError:
                                continue

                            if isinstance(chunk.get("usage"), dict):
                                usage = chunk["usage"]
                            if isinstance(chunk.get("stats"), dict):
                                server_stats = _extract_server_stats(chunk["stats"])

                            choices = chunk.get("choices") or []
                            if not choices:
                                continue
                            choice = choices[0]
                            if choice.get("finish_reason"):
                                finish_reason = str(choice["finish_reason"])
                            delta = choice.get("delta") or {}

                            rc = delta.get("reasoning_content")
                            if rc:
                                if first_token_t is None:
                                    first_token_t = time.monotonic()
                                reasoning_parts.append(str(rc))

                            text_delta = delta.get("content")
                            if text_delta:
                                if first_token_t is None:
                                    first_token_t = time.monotonic()
                                content_parts.append(str(text_delta))

                            tc_delta = delta.get("tool_calls")
                            if isinstance(tc_delta, list) and tc_delta:
                                if first_token_t is None:
                                    first_token_t = time.monotonic()
                                _merge_tool_call_deltas(tool_acc, tc_delta)

                    end_t = time.monotonic()
                    latency_s = max(0.0, end_t - start_t)
                    ttft_s = (
                        max(0.0, first_token_t - start_t)
                        if first_token_t is not None
                        else latency_s
                    )

                    raw_text = "".join(content_parts)
                    raw_reasoning = "".join(reasoning_parts) or None
                    clean_text, reasoning, reasoning_source = extract_reasoning(
                        raw_text, raw_reasoning, model.reasoning.output
                    )

                    tool_calls = [tool_acc[idx] for idx in sorted(tool_acc)]
                    prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
                    completion_tokens = int(usage.get("completion_tokens", 0) or 0)
                    details = usage.get("completion_tokens_details") or {}
                    reasoning_tokens = int(details.get("reasoning_tokens", 0) or 0)

                    gen_window = latency_s - ttft_s if latency_s > ttft_s else latency_s
                    tok_per_s = (
                        round(completion_tokens / max(gen_window, 1e-6), 3)
                        if completion_tokens > 0
                        else 0.0
                    )

                    error: ErrorType | None = None
                    if (
                        ctx_limit > 0
                        and prompt_tokens > ctx_limit
                        or (
                            expected_prompt_tokens is not None
                            and expected_prompt_tokens > 0
                            and prompt_tokens > 0
                            and prompt_tokens < expected_prompt_tokens * (1.0 - truncation_tol)
                        )
                    ):
                        error = "context_overflow"

                    assistant_msg: dict[str, Any] = {"role": "assistant", "content": clean_text}
                    if tool_calls:
                        assistant_msg["tool_calls"] = tool_calls

                    return Completion(
                        text=clean_text,
                        reasoning=reasoning,
                        reasoning_source=reasoning_source,
                        tool_calls=tool_calls,
                        messages=[*final_messages, assistant_msg],
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        reasoning_tokens=reasoning_tokens,
                        ttft_s=round(ttft_s, 6),
                        latency_s=round(latency_s, 6),
                        tok_per_s=tok_per_s,
                        server_stats=server_stats,
                        error=error,
                        finish_reason=finish_reason,
                        raw_response={"usage": usage, "stats": server_stats} if usage else None,
                    )
                except httpx.TimeoutException as exc:
                    return Completion(
                        text="",
                        messages=final_messages,
                        error="timeout",
                        raw_response={"error": str(exc)},
                    )
                except httpx.TransportError as exc:
                    last_error = "api_error"
                    last_detail = str(exc)
                    if attempt < len(self.retry_delays):
                        time.sleep(self.retry_delays[attempt])
                        continue

        return Completion(
            text="",
            messages=final_messages,
            error=last_error,
            raw_response={"error": last_detail},
        )

    def chat_loop(
        self,
        model: ModelSpec,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        tool_executor: Callable[[str, dict[str, Any]], str],
        *,
        max_turns: int = 8,
        thinking: bool = True,
        seed: int | None = None,
        response_format: dict[str, Any] | None = None,
        loaded_ctx: int | None = None,
        expected_prompt_tokens: int | None = None,
    ) -> Completion:
        """Multi-turn tool-calling loop for agentic suites (S1/S2)."""
        convo = [dict(m) for m in messages]
        total_prompt = 0
        total_completion = 0
        total_reasoning = 0
        total_latency = 0.0
        first_ttft: float | None = None
        last_comp: Completion | None = None
        tool_trace: list[dict[str, Any]] = []

        for turn in range(max_turns):
            comp = self.complete(
                model,
                convo,
                thinking=thinking,
                seed=seed,
                tools=tools,
                response_format=response_format,
                loaded_ctx=loaded_ctx,
                expected_prompt_tokens=expected_prompt_tokens,
            )
            last_comp = comp
            total_prompt += comp.prompt_tokens
            total_completion += comp.completion_tokens
            total_reasoning += comp.reasoning_tokens
            total_latency += comp.latency_s
            if first_ttft is None:
                first_ttft = comp.ttft_s

            if comp.error is not None:
                return comp.model_copy(
                    update={
                        "prompt_tokens": total_prompt,
                        "completion_tokens": total_completion,
                        "reasoning_tokens": total_reasoning,
                        "latency_s": round(total_latency, 6),
                        "ttft_s": first_ttft or 0.0,
                        "raw_response": {
                            **(comp.raw_response or {}),
                            "tool_trace": tool_trace,
                        },
                    }
                )

            assistant_msg: dict[str, Any] = {"role": "assistant", "content": comp.text}
            if comp.tool_calls:
                assistant_msg["tool_calls"] = comp.tool_calls
            convo.append(assistant_msg)

            if not comp.tool_calls:
                tok_per_s = (
                    round(total_completion / max(total_latency, 1e-6), 3)
                    if total_completion > 0
                    else 0.0
                )
                return comp.model_copy(
                    update={
                        "messages": convo,
                        "prompt_tokens": total_prompt,
                        "completion_tokens": total_completion,
                        "reasoning_tokens": total_reasoning,
                        "latency_s": round(total_latency, 6),
                        "ttft_s": first_ttft or 0.0,
                        "tok_per_s": tok_per_s,
                        "raw_response": {
                            **(comp.raw_response or {}),
                            "tool_trace": tool_trace,
                        },
                    }
                )

            if turn == max_turns - 1:
                break

            for tc in comp.tool_calls:
                fn = tc.get("function") or {}
                fn_name = str(fn.get("name", ""))
                raw_args = fn.get("arguments", "{}")
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                except (TypeError, ValueError, json.JSONDecodeError) as exc:
                    tool_output = f"tool_error: invalid arguments ({type(exc).__name__})"
                else:
                    try:
                        tool_output = tool_executor(fn_name, args)
                    except Exception as exc:
                        safe_type = type(exc).__name__
                        tool_output = f"tool_error: {safe_type}"
                        tool_trace.append(
                            {
                                "tool_call_id": str(tc.get("id", "")),
                                "name": fn_name,
                                "error": f"{safe_type}: {exc}",
                            }
                        )
                convo.append(
                    {
                        "role": "tool",
                        "tool_call_id": str(tc.get("id", "")),
                        "content": tool_output,
                    }
                )

        return Completion(
            text=last_comp.text if last_comp else "",
            reasoning=last_comp.reasoning if last_comp else None,
            reasoning_source=last_comp.reasoning_source if last_comp else "none",
            tool_calls=last_comp.tool_calls if last_comp else [],
            messages=convo,
            prompt_tokens=total_prompt,
            completion_tokens=total_completion,
            reasoning_tokens=total_reasoning,
            ttft_s=first_ttft or 0.0,
            latency_s=round(total_latency, 6),
            tok_per_s=0.0,
            error="tool_loop_limit",
            finish_reason="tool_loop_limit",
            raw_response={"tool_trace": tool_trace},
        )
