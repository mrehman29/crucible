"""S2 plugin entry point."""
# ruff: noqa: E402

from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from crucible.registry import register_suite
from crucible.schema import Completion, Grade, Task
from suites.s2_tools.catalog import schemas
from suites.s2_tools.generator import generate_tasks
from suites.s2_tools.grader import grade_completion
from suites.s2_tools.schema_check import validate
from suites.s2_tools.world import World


@register_suite("s2_tools")
class S2ToolsSuite:
    name = "s2_tools"
    options_schema = {
        "type": "object",
        "properties": {
            "n_tasks": {"type": "integer", "minimum": 1},
            "max_turns": {"type": "integer", "minimum": 1},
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
                        f"Use tools only when needed. Today is {task.meta.get('today')}. "
                        "Independent tools may be called together."
                    ),
                },
                {"role": "user", "content": task.prompt or ""},
            ],
            "tools": schemas(list(task.meta.get("tool_names", []))),
            "max_turns": int(task.meta.get("max_turns", 10)),
        }

    def tool_executor(self, task: Task):  # type: ignore[no-untyped-def]
        world = World(str(task.meta["world_key"]))
        names = set(task.meta.get("tool_names", []))

        def execute(name: str, args: dict[str, object]) -> str:
            if name not in names:
                return json.dumps({"error": "unknown_tool"})
            errors = validate(
                args,
                __import__("suites.s2_tools.catalog", fromlist=["TOOLS"]).TOOLS[name],
                allow_defaults=True,
            )
            if errors:
                return json.dumps({"error": "invalid_argument"})
            return json.dumps(world.call(name, args), sort_keys=True)

        return execute

    def grade(self, task: Task, completion: Completion) -> Grade:
        return grade_completion(task, completion)
