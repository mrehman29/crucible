"""S1 plugin entry point."""
# ruff: noqa: E402

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from crucible.registry import register_suite
from crucible.schema import Completion, Grade, Task
from suites.s1_coding.generator import generate_tasks
from suites.s1_coding.grader import grade_completion
from suites.s1_coding.workspace import Workspace


@register_suite("s1_coding")
class S1CodingSuite:
    name = "s1_coding"
    options_schema = {
        "type": "object",
        "properties": {
            "n_tasks": {"type": "integer", "minimum": 1},
            "max_turns": {"type": "integer", "minimum": 1},
            "variants": {"type": "boolean"},
        },
    }

    def generate(self, seed: int, n: int, options: dict[str, object]) -> list[Task]:
        return generate_tasks(seed, n, options)

    def build_messages(self, task: Task) -> dict[str, object]:
        return {
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Use tools to inspect files, edit code, and run visible tests. "
                        "Hidden tests run after you finish. Call finish() when done. "
                        "Paths are relative to the repository root. Use the standard "
                        "library only and do not use the network."
                    ),
                },
                {"role": "user", "content": task.prompt or ""},
            ],
            "tools": Workspace.tool_schemas(),
            "max_turns": int(task.meta.get("max_turns", 25)),
        }

    def tool_executor(self, task: Task) -> object:
        workspace = Workspace.from_task(task)

        def execute(name: str, args: dict[str, object]) -> str:
            return workspace.execute(name, args)

        return execute

    def grade(self, task: Task, completion: Completion) -> Grade:
        return grade_completion(task, completion)
