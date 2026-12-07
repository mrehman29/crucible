"""Built-in deterministic smoke suite used by studies/_ci_smoke."""

from __future__ import annotations

import random
import re
from typing import Any

from crucible.registry import register_suite
from crucible.schema import Completion, Grade, Task


@register_suite("_smoke_math")
class SmokeMathSuite:
    """Minimal deterministic arithmetic suite for CI smoke testing."""

    name = "_smoke_math"
    options_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "n_tasks": {"type": "integer", "minimum": 1, "default": 2},
        },
    }

    def generate(self, seed: int, n: int, options: dict[str, Any]) -> list[Task]:
        count = int(options.get("n_tasks", n))
        rng = random.Random(seed)
        tasks: list[Task] = []
        for idx in range(count):
            a = rng.randint(1, 50)
            b = rng.randint(1, 50)
            expected = a + b
            prompt = f"Compute {a} + {b}. Reply with only the integer."
            tasks.append(
                Task(
                    task_id=f"smoke-math-{idx:04d}",
                    suite=self.name,
                    seed_set="public",
                    seed=seed,
                    bucket="arithmetic",
                    prompt=prompt,
                    meta={"a": a, "b": b, "expected": expected},
                )
            )
        return tasks

    def build_messages(self, task: Task) -> dict[str, Any]:
        return {
            "messages": [
                {
                    "role": "system",
                    "content": "You are a concise calculator. Reply with only the integer.",
                },
                {"role": "user", "content": task.prompt or ""},
            ]
        }

    def grade(self, task: Task, completion: Completion) -> Grade:
        if completion.error is not None:
            return Grade(
                score=0.0,
                passed=False,
                reason=f"completion error: {completion.error}",
                rules=[{"text": "no completion error", "passed": False}],
                detail={"expected": task.meta.get("expected"), "got": None},
            )
        expected = int(task.meta["expected"])
        matches = re.findall(r"-?\d+", completion.text.strip())
        if not matches:
            return Grade(
                score=0.0,
                passed=False,
                reason="no integer found in response",
                rules=[{"text": "contains integer", "passed": False}],
                detail={"expected": expected, "got": completion.text},
            )
        got = int(matches[-1])
        ok = got == expected
        return Grade(
            score=1.0 if ok else 0.0,
            passed=ok,
            reason="exact match" if ok else f"expected {expected}, got {got}",
            rules=[{"text": "matches expected integer", "passed": ok}],
            detail={"expected": expected, "got": got},
        )
