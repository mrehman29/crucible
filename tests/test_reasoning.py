"""Tests for crucible/reasoning.py."""

from __future__ import annotations

import pytest
from crucible.reasoning import apply_reasoning_toggle, extract_reasoning
from crucible.schema import ReasoningSpec


def test_chat_template_kwargs_toggle() -> None:
    spec = ReasoningSpec(
        supports_thinking=True,
        toggle="chat_template_kwargs",
        on={"chat_template_kwargs": {"enable_thinking": True}},
        off={"chat_template_kwargs": {"enable_thinking": False}},
        output="auto",
    )
    payload_on, msgs_on = apply_reasoning_toggle(
        {}, [{"role": "user", "content": "hi"}], spec, True
    )
    assert payload_on["chat_template_kwargs"] == {"enable_thinking": True}
    assert msgs_on == [{"role": "user", "content": "hi"}]

    payload_off, _ = apply_reasoning_toggle({}, [{"role": "user", "content": "hi"}], spec, False)
    assert payload_off["chat_template_kwargs"] == {"enable_thinking": False}


def test_prompt_switch_toggle() -> None:
    spec = ReasoningSpec(
        supports_thinking=True,
        toggle="prompt_switch",
        on={"role": "user", "suffix": " /think"},
        off={"role": "user", "suffix": " /no_think"},
        output="think_tags",
    )
    _, msgs_on = apply_reasoning_toggle({}, [{"role": "user", "content": "hello"}], spec, True)
    assert msgs_on[0]["content"] == "hello /think"

    _, msgs_off = apply_reasoning_toggle({}, [{"role": "user", "content": "hello"}], spec, False)
    assert msgs_off[0]["content"] == "hello /no_think"


def test_reasoning_effort_toggle() -> None:
    spec = ReasoningSpec(
        supports_thinking=True,
        toggle="reasoning_effort",
        on={},
        off={"reasoning_effort": "none"},
        output="auto",
    )
    payload_on, msgs_on = apply_reasoning_toggle(
        {}, [{"role": "user", "content": "hi"}], spec, True
    )
    assert "reasoning_effort" not in payload_on
    assert msgs_on == [{"role": "user", "content": "hi"}]

    payload_off, msgs_off = apply_reasoning_toggle(
        {}, [{"role": "user", "content": "hi"}], spec, False
    )
    assert payload_off["reasoning_effort"] == "none"
    assert msgs_off == [{"role": "user", "content": "hi"}]

    spec_explicit = ReasoningSpec(
        supports_thinking=True,
        toggle="reasoning_effort",
        on={"reasoning_effort": "high"},
        off={"reasoning_effort": "none"},
        output="auto",
    )
    payload_high, _ = apply_reasoning_toggle(
        {}, [{"role": "user", "content": "hi"}], spec_explicit, True
    )
    assert payload_high["reasoning_effort"] == "high"

    spec_clear = ReasoningSpec(
        supports_thinking=True,
        toggle="reasoning_effort",
        on={"reasoning_effort": None},
        off={"reasoning_effort": "none"},
        output="auto",
    )
    payload_cleared, _ = apply_reasoning_toggle(
        {"reasoning_effort": "none"}, [{"role": "user", "content": "hi"}], spec_clear, True
    )
    assert "reasoning_effort" not in payload_cleared

    bad_spec = ReasoningSpec(
        supports_thinking=True,
        toggle="reasoning_effort",
        on={"other_key": "bad"},
        off={},
        output="auto",
    )
    with pytest.raises(ValueError, match="reasoning_effort"):
        apply_reasoning_toggle({}, [{"role": "user", "content": "hi"}], bad_spec, True)


def test_extract_reasoning_auto_and_explicit() -> None:
    text, r, src = extract_reasoning("42", "step 1", "auto")
    assert text == "42"
    assert r == "step 1"
    assert src == "reasoning_content"

    text2, r2, src2 = extract_reasoning("<think>plan</think>\n42", None, "auto")
    assert text2 == "42"
    assert r2 == "plan"
    assert src2 == "think_tags"

    text3, r3, src3 = extract_reasoning("<think>plan</think>42", "step 1", "none")
    assert text3 == "<think>plan</think>42"
    assert r3 is None
    assert src3 == "none"
