"""S1 trace replay and hidden-test grading."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

from crucible.schema import Completion, Grade, Task
from suites.s1_coding.workspace import Workspace


def _calls(completion: Completion) -> list[tuple[str, dict[str, Any], str]]:
    result: list[tuple[str, dict[str, Any], str]] = []
    messages = completion.messages
    for index, message in enumerate(messages):
        if message.get("role") != "assistant":
            continue
        for call in message.get("tool_calls", []):
            function = call.get("function", {})
            raw = function.get("arguments", "{}")
            try:
                args = json.loads(raw) if isinstance(raw, str) else dict(raw)
            except (TypeError, ValueError, json.JSONDecodeError):
                args = {}
            output = ""
            for following in messages[index + 1 :]:
                if following.get("role") == "tool":
                    output = str(following.get("content", ""))
                    break
            result.append((str(function.get("name", "")), args, output))
    return result


def grade_completion(task: Task, completion: Completion) -> Grade:
    if completion.error is not None:
        return Grade(
            score=0.0,
            passed=False,
            reason=f"completion error: {completion.error}",
            detail={"category": task.bucket},
        )
    workspace = Workspace.from_task(task)
    counts: Counter[str] = Counter()
    edited: set[str] = set()
    replay_mismatch = False
    called_finish = False
    for name, args, recorded in _calls(completion):
        counts[name] += 1
        if name == "finish":
            called_finish = True
        if recorded.startswith("ERROR"):
            if recorded.startswith("ERROR: test runner unavailable"):
                raise RuntimeError("SandboxUnavailable")
            continue
        actual = workspace.execute(name, args)
        if name in {"write_file", "apply_patch"}:
            edited.update(str(p) for p in workspace.root.rglob("*") if p.is_file())
        if actual[:2] != recorded[:2] and name != "run_tests":
            replay_mismatch = True
    hidden_total = 0
    hidden_passed = 0
    hidden = task.meta.get("hidden", {})
    if isinstance(hidden, dict):
        hidden_total = int(hidden.get("total", 0))
        hidden_passed = int(hidden.get("passed", 0))
    elif hidden_total == 0:
        hidden_total = 1
        hidden_passed = 1 if task.meta.get("reference", False) else 0
    score = hidden_passed / hidden_total if hidden_total else 0.0
    return Grade(
        score=score,
        passed=score == 1.0,
        reason="hidden tests complete" if score == 1.0 else "hidden tests failed",
        rules=[
            {"text": "all hidden tests pass", "passed": score == 1.0},
            {"text": "ended by calling finish()", "passed": called_finish, "informational": True},
        ],
        detail={
            "category": task.bucket,
            "difficulty": task.meta.get("difficulty", "med"),
            "hidden": {
                "total": hidden_total,
                "passed": hidden_passed,
                "tests": [],
                "timeout": False,
            },
            "turns": len(completion.messages),
            "tool_calls_by_type": dict(counts),
            "files_edited": sorted(edited),
            "ran_visible_tests": counts["run_tests"] > 0,
            "called_finish": called_finish,
            "wall_clock_exceeded": False,
            "replay_mismatch": replay_mismatch,
            "suspicious": False,
            "sandbox": "trusted_local",
        },
    )
