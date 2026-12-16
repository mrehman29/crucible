"""Reasoning toggle application and reasoning output extraction."""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from typing import Any, Literal

from crucible.registry import get_reasoning_toggle, register_reasoning_toggle
from crucible.schema import ReasoningSpec

_THINK_TAG_RE = re.compile(r"<think>(.*?)</think>", re.DOTALL)

ToggleHandler = Callable[
    [dict[str, Any], list[dict[str, Any]], ReasoningSpec, bool],
    tuple[dict[str, Any], list[dict[str, Any]]],
]


@register_reasoning_toggle("none")
def _toggle_none(
    payload: dict[str, Any],
    messages: list[dict[str, Any]],
    spec: ReasoningSpec,
    thinking: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    return payload, messages


@register_reasoning_toggle("chat_template_kwargs")
def _toggle_chat_template_kwargs(
    payload: dict[str, Any],
    messages: list[dict[str, Any]],
    spec: ReasoningSpec,
    thinking: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    cfg = spec.on if thinking else spec.off
    if cfg:
        for key, value in cfg.items():
            if key not in {"chat_template_kwargs", "extra_body"}:
                raise ValueError(
                    f"chat_template_kwargs toggle may only set {key!r} through "
                    "chat_template_kwargs or extra_body"
                )
            if isinstance(value, dict) and isinstance(payload.get(key), dict):
                merged = dict(payload[key])
                merged.update(value)
                payload[key] = merged
            else:
                payload[key] = copy.deepcopy(value)
    return payload, messages


@register_reasoning_toggle("reasoning_effort")
def _toggle_reasoning_effort(
    payload: dict[str, Any],
    messages: list[dict[str, Any]],
    spec: ReasoningSpec,
    thinking: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    cfg = spec.on if thinking else spec.off
    if cfg:
        for key, value in cfg.items():
            if key != "reasoning_effort":
                raise ValueError(
                    f"reasoning_effort toggle may only set 'reasoning_effort', got {key!r}"
                )
            if value is None:
                payload.pop("reasoning_effort", None)
            else:
                payload["reasoning_effort"] = copy.deepcopy(value)
    return payload, messages


@register_reasoning_toggle("prompt_switch")
def _toggle_prompt_switch(
    payload: dict[str, Any],
    messages: list[dict[str, Any]],
    spec: ReasoningSpec,
    thinking: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    cfg = spec.on if thinking else spec.off
    if not cfg:
        return payload, messages

    updated = [dict(m) for m in messages]
    prefix = str(cfg.get("prefix", ""))
    suffix = str(cfg.get("suffix", ""))
    target_role = str(cfg.get("role", "system"))

    if prefix or suffix:
        for idx, msg in enumerate(updated):
            if msg.get("role") == target_role:
                content = str(msg.get("content", ""))
                updated[idx]["content"] = f"{prefix}{content}{suffix}"
                break
        else:
            if target_role == "system":
                updated.insert(0, {"role": "system", "content": f"{prefix}{suffix}".strip()})
            elif updated:
                content = str(updated[-1].get("content", ""))
                updated[-1]["content"] = f"{prefix}{content}{suffix}"
    return payload, updated


def apply_reasoning_toggle(
    payload: dict[str, Any],
    messages: list[dict[str, Any]],
    spec: ReasoningSpec,
    thinking: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Apply `ModelSpec.reasoning` toggle to request payload and messages."""
    new_payload = dict(payload)
    new_messages = [dict(m) for m in messages]
    if not spec.supports_thinking:
        return new_payload, new_messages
    handler: ToggleHandler = get_reasoning_toggle(spec.toggle)
    return handler(new_payload, new_messages, spec, thinking)


def extract_reasoning(
    content: str,
    reasoning_content: str | None,
    output_mode: Literal["auto", "reasoning_content", "think_tags", "none"] = "auto",
) -> tuple[str, str | None, Literal["reasoning_content", "think_tags", "none"]]:
    """Extract reasoning trace and return `(clean_text, reasoning, source)`."""
    if output_mode == "none":
        return content, None, "none"

    if output_mode in {"auto", "reasoning_content"} and reasoning_content:
        return content, reasoning_content, "reasoning_content"

    if output_mode in {"auto", "think_tags"}:
        matches = _THINK_TAG_RE.findall(content)
        if matches:
            reasoning = "\n".join(m.strip() for m in matches if m.strip())
            clean_text = _THINK_TAG_RE.sub("", content).strip()
            return clean_text, reasoning or None, "think_tags"

    return content, None, "none"
