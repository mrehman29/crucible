"""S2 trace grader."""

from __future__ import annotations

import json
from typing import Any

from crucible.schema import Completion, Grade, Task
from suites.s2_tools.catalog import TOOLS
from suites.s2_tools.schema_check import validate


def grade_completion(task: Task, completion: Completion) -> Grade:
    counters = {
        "invalid_json_args": 0,
        "hallucinated_tool": 0,
        "unnecessary_call": 0,
        "missed_parallelism": 0,
        "schema_violations": 0,
        "forbidden_calls": 0,
    }
    expected = task.meta.get("golden", {}).get("calls", [])
    calls: list[dict[str, Any]] = []
    for message in completion.messages:
        for call in message.get("tool_calls", []) if message.get("role") == "assistant" else []:
            fn = call.get("function", {})
            raw = fn.get("arguments", "{}")
            try:
                args = json.loads(raw) if isinstance(raw, str) else dict(raw)
            except (TypeError, ValueError, json.JSONDecodeError):
                counters["invalid_json_args"] += 1
                continue
            name = str(fn.get("name", ""))
            calls.append({"name": name, "args": args})
            if name not in task.meta.get("tool_names", []) or name not in TOOLS:
                counters["hallucinated_tool"] += 1
                counters["forbidden_calls"] += 1
                continue
            errors = validate(args, TOOLS[name], allow_defaults=True)
            if errors:
                counters["schema_violations"] += 1
    matched = 0
    for wanted in expected:
        if any(call["name"] == wanted["name"] and call["args"] == wanted["args"] for call in calls):
            matched += 1
    unnecessary = max(0, len(calls) - matched - counters["forbidden_calls"])
    counters["unnecessary_call"] = unnecessary
    denominator = len(expected) + counters["forbidden_calls"] + unnecessary
    partial = 0.0 if denominator == 0 else min(0.99, matched / denominator)
    facts = [str(x) for x in task.meta.get("final", {}).get("facts", [])]
    final_ok = (
        all(fact in completion.text for fact in facts)
        if facts
        else bool(completion.text.strip()) and not calls
    )
    score = (
        1.0
        if matched == len(expected) and not counters["forbidden_calls"] and final_ok
        else partial
    )
    return Grade(
        score=score,
        passed=score == 1.0,
        reason="tool trace and answer match" if score == 1 else "tool trace mismatch",
        rules=[
            {"text": "required calls match", "passed": matched == len(expected)},
            {"text": "no forbidden calls", "passed": not counters["forbidden_calls"]},
            {"text": "final answer/state correct", "passed": final_ok},
        ],
        detail={
            "category": task.bucket,
            "counters": counters,
            "calls": [
                {
                    "turn": 0,
                    "name": call["name"],
                    "verdict": "matched" if call in calls[:matched] else "unnecessary",
                }
                for call in calls
            ],
            "final": {
                "facts_found": sum(fact in completion.text for fact in facts),
                "facts_total": len(facts),
                "state_ok": final_ok,
            },
        },
    )
