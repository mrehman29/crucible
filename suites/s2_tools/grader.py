"""S2 trace grader."""

from __future__ import annotations

import json
from typing import Any

from crucible.schema import Completion, Grade, Task
from suites.s2_tools.catalog import TOOLS
from suites.s2_tools.normalize import equal
from suites.s2_tools.schema_check import validate
from suites.s2_tools.world import World


def grade_completion(task: Task, completion: Completion) -> Grade:
    counters = {
        "invalid_json_args": 0,
        "hallucinated_tool": 0,
        "unnecessary_call": 0,
        "missed_parallelism": 0,
        "schema_violations": 0,
        "forbidden_calls": 0,
    }
    if completion.error is not None:
        return Grade(
            score=0.0,
            passed=False,
            reason="completion error",
            rules=[],
            detail={
                "category": task.bucket,
                "counters": counters,
                "calls": [],
                "final": {"facts_found": 0, "facts_total": 0, "state_ok": False},
            },
        )
    expected = task.meta.get("golden", {}).get("calls", [])
    calls: list[dict[str, Any]] = []
    for turn, message in enumerate(completion.messages):
        for call in message.get("tool_calls", []) if message.get("role") == "assistant" else []:
            fn = call.get("function", {})
            raw = fn.get("arguments", "{}")
            try:
                args = json.loads(raw) if isinstance(raw, str) else dict(raw)
            except (TypeError, ValueError, json.JSONDecodeError):
                counters["invalid_json_args"] += 1
                calls.append(
                    {
                        "name": str(fn.get("name", "")),
                        "args": None,
                        "turn": turn,
                        "verdict": "invalid_json",
                    }
                )
                continue
            name = str(fn.get("name", ""))
            item: dict[str, Any] = {
                "name": name,
                "args": args,
                "turn": turn,
                "verdict": "unmatched",
            }
            calls.append(item)
            if name not in task.meta.get("tool_names", []) or name not in TOOLS:
                counters["hallucinated_tool"] += 1
                counters["forbidden_calls"] += 1
                item["verdict"] = "hallucinated"
                continue
            errors = validate(args, TOOLS[name], allow_defaults=True)
            if errors:
                counters["schema_violations"] += 1
                item["verdict"] = "schema_error"
    matched = 0
    used: set[int] = set()
    last_turn = -1
    for required_idx, wanted in enumerate(expected):
        for index, call in enumerate(calls):
            if index in used or call["args"] is None or call["name"] != wanted["name"]:
                continue
            schema = TOOLS[call["name"]]
            if validate(call["args"], schema, allow_defaults=True):
                continue
            if call["turn"] < last_turn:
                continue
            props = schema.get("properties", {})
            actual = {
                key: call["args"].get(key, spec.get("default"))
                for key, spec in props.items()
                if key in call["args"] or "default" in spec
            }
            wanted_args = {
                key: wanted["args"].get(key, spec.get("default"))
                for key, spec in props.items()
                if key in wanted["args"] or "default" in spec
            }
            if all(
                equal(
                    actual.get(key),
                    value,
                    "date" if props.get(key, {}).get("format") == "date" else None,
                )
                for key, value in wanted_args.items()
            ):
                used.add(index)
                call["verdict"] = "matched"
                call["required_idx"] = required_idx
                last_turn = call["turn"]
                matched += 1
                break
    for index, call in enumerate(calls):
        if index in used or call["verdict"] in {"invalid_json", "schema_error"}:
            continue
        if call["name"] == "refund_order" or task.bucket == "no_tool":
            call["verdict"] = "forbidden"
            counters["forbidden_calls"] += 1
        else:
            call["verdict"] = "unnecessary"
    unnecessary = sum(call["verdict"] == "unnecessary" for call in calls)
    counters["unnecessary_call"] = unnecessary
    if task.bucket == "parallel" and expected:
        turns = {calls[i]["turn"] for i in used}
        counters["missed_parallelism"] = int(len(turns) > 1)
    denominator = len(expected) + counters["forbidden_calls"] + unnecessary
    partial = 0.0 if denominator == 0 else min(0.99, matched / denominator)
    facts = [str(x) for x in task.meta.get("final", {}).get("facts", [])]
    world = World(str(task.meta.get("world_key", "")))
    for call in calls:
        if call["args"] is not None and call["verdict"] in {"matched", "unnecessary"}:
            world.call(call["name"], call["args"])
    state_ok = world.state_diff() == task.meta.get("final", {}).get("state_diff", [])
    final_ok = (
        all(fact in completion.text for fact in facts)
        if facts
        else bool(completion.text.strip()) and not calls
    ) and state_ok
    score = (
        1.0
        if matched == len(expected)
        and not counters["forbidden_calls"]
        and not counters["unnecessary_call"]
        and not counters["invalid_json_args"]
        and not counters["schema_violations"]
        and final_ok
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
                {key: value for key, value in call.items() if key != "args"} for call in calls
            ],
            "final": {
                "facts_found": sum(fact in completion.text for fact in facts),
                "facts_total": len(facts),
                "state_ok": state_ok,
            },
        },
    )
