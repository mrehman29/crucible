"""S1 trace replay and hidden-test grading."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from crucible.schema import Completion, Grade, Task
from suites.s1_coding.sandbox import TrustedLocal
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
            call_id = call.get("id")
            for following in messages[index + 1 :]:
                if following.get("role") == "tool":
                    if call_id and following.get("tool_call_id") not in {call_id, None}:
                        continue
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
    hidden_total = hidden_passed = 0
    try:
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
                edited.update(
                    str(p.relative_to(workspace.root))
                    for p in workspace.root.rglob("*")
                    if p.is_file()
                )
            if actual[:2] != recorded[:2] and name != "run_tests":
                replay_mismatch = True
        task_dir = Path(__file__).parent / str(task.meta.get("task_dir_rel", ""))
        hidden_dir = task_dir / "hidden_tests"
        harness_dir = Path(__file__).parent / "harness"
        if hidden_dir.is_dir():
            if isinstance(workspace.sandbox, TrustedLocal):
                command = [
                    "python3",
                    "-I",
                    str(harness_dir / "run_unittests.py"),
                    "--tests",
                    str(hidden_dir),
                    "--code",
                    str(workspace.root),
                ]
                result = workspace.sandbox.run(
                    command,
                    work_dir=workspace.root,
                    timeout_s=float(task.meta.get("test_timeout_s", 60)),
                )
            else:
                command = [
                    "python3",
                    "-I",
                    "/harness/run_unittests.py",
                    "--tests",
                    "/hidden",
                    "--code",
                    "/workspace",
                ]
                result = workspace.sandbox.run(
                    command,
                    work_dir=workspace.root,
                    ro_mounts={hidden_dir: Path("/hidden"), harness_dir: Path("/harness")},
                    timeout_s=float(task.meta.get("test_timeout_s", 60)),
                )
            if result.infra_error:
                raise RuntimeError("SandboxUnavailable")
            match = re.search(
                r"CRUCIBLE_RESULT_BEGIN\s*\n(.*?)\nCRUCIBLE_RESULT_END",
                result.stdout,
                re.S,
            )
            if match:
                payload = json.loads(match.group(1))
                hidden_total = int(payload.get("counts", {}).get("total", 0))
                hidden_passed = int(payload.get("counts", {}).get("passed", 0))
        score = hidden_passed / hidden_total if hidden_total else 0.0
    finally:
        workspace.cleanup()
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
            "sandbox": type(workspace.sandbox).__name__.removesuffix("Sandbox").lower(),
        },
    )
