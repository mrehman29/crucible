"""S5 instruction following and structured output suite."""

from __future__ import annotations

import functools
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SUITES_DIR = str(Path(__file__).resolve().parent.parent)
if _SUITES_DIR not in sys.path:
    sys.path.insert(0, _SUITES_DIR)

from crucible.registry import register_suite  # noqa: E402
from crucible.schema import Completion, Grade, Task  # noqa: E402
from s5_ifeval._common import validate_unknown_options  # noqa: E402
from s5_ifeval.generator import generate_all_tasks  # noqa: E402
from s5_ifeval.grader import grade_task  # noqa: E402

GEN_VERSION = 1
SUITE_NAME = "s5_ifeval"

DEFAULT_TYPES = ("constraints", "json", "adherence", "persistence")
DEFAULT_CONSTRAINT_COUNTS = (1, 2, 4, 6)
DEFAULT_DOC_KINDS = ("invoice", "resume", "bug_report")
ALLOWED_OPTIONS = frozenset(
    {
        "types",
        "constraint_counts",
        "per_count",
        "json_per_variant",
        "adherence",
        "persistence",
        "json_doc_kinds",
    }
)


@dataclass(frozen=True)
class S5Options:
    types: tuple[str, ...] = DEFAULT_TYPES
    constraint_counts: tuple[int, ...] = DEFAULT_CONSTRAINT_COUNTS
    per_count: int = 20
    json_per_variant: int = 30
    adherence: int = 40
    persistence: int = 30
    json_doc_kinds: tuple[str, ...] = DEFAULT_DOC_KINDS
    n_tasks: int | None = None


def _resolve_options(options: dict[str, Any]) -> S5Options:
    validate_unknown_options(options, ALLOWED_OPTIONS, SUITE_NAME)
    types = tuple(str(x) for x in options.get("types", DEFAULT_TYPES))
    constraint_counts = tuple(
        int(x) for x in options.get("constraint_counts", DEFAULT_CONSTRAINT_COUNTS)
    )
    per_count = int(options.get("per_count", 20))
    json_per_variant = int(options.get("json_per_variant", 30))
    adherence = int(options.get("adherence", 40))
    persistence = int(options.get("persistence", 30))
    json_doc_kinds = tuple(str(x) for x in options.get("json_doc_kinds", DEFAULT_DOC_KINDS))
    n_tasks = (
        int(options["n_tasks"])
        if "n_tasks" in options and options["n_tasks"] is not None
        else None
    )
    if not types or any(t not in DEFAULT_TYPES for t in types):
        raise ValueError(f"s5_ifeval: types must be subset of {DEFAULT_TYPES}")
    if not constraint_counts or any(c < 1 for c in constraint_counts):
        raise ValueError("s5_ifeval: constraint_counts must be positive integers")
    if per_count < 1 or json_per_variant < 1 or adherence < 1 or persistence < 1:
        raise ValueError("s5_ifeval: counts must be >= 1")
    if not json_doc_kinds or any(k not in DEFAULT_DOC_KINDS for k in json_doc_kinds):
        raise ValueError(f"s5_ifeval: json_doc_kinds must be subset of {DEFAULT_DOC_KINDS}")
    if n_tasks is not None and n_tasks < 1:
        raise ValueError("s5_ifeval: n_tasks must be >= 1")
    return S5Options(
        types=types,
        constraint_counts=constraint_counts,
        per_count=per_count,
        json_per_variant=json_per_variant,
        adherence=adherence,
        persistence=persistence,
        json_doc_kinds=json_doc_kinds,
        n_tasks=n_tasks,
    )


@functools.lru_cache(maxsize=8)
def _generate_cached(seed: int, options_json: str) -> tuple[dict[str, Any], ...]:
    opts = _resolve_options(json.loads(options_json))
    return generate_all_tasks(
        SUITE_NAME,
        GEN_VERSION,
        seed,
        types=opts.types,
        constraint_counts=opts.constraint_counts,
        per_count=opts.per_count,
        json_per_variant=opts.json_per_variant,
        adherence_n=opts.adherence,
        persistence_n=opts.persistence,
        json_doc_kinds=opts.json_doc_kinds,
        n_tasks=opts.n_tasks,
    )


@register_suite(SUITE_NAME)
class S5IFEvalSuite:
    """Instruction following and structured JSON output suite."""

    name = SUITE_NAME
    options_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "types": {"type": "array", "items": {"type": "string"}},
            "constraint_counts": {"type": "array", "items": {"type": "integer", "minimum": 1}},
            "per_count": {"type": "integer", "minimum": 1, "default": 20},
            "json_per_variant": {"type": "integer", "minimum": 1, "default": 30},
            "adherence": {"type": "integer", "minimum": 1, "default": 40},
            "persistence": {"type": "integer", "minimum": 1, "default": 30},
            "json_doc_kinds": {"type": "array", "items": {"type": "string"}},
            "n_tasks": {"type": "integer", "minimum": 1},
        },
        "additionalProperties": False,
    }

    def generate(self, seed: int, n: int, options: dict[str, Any]) -> list[Task]:
        _ = n
        options_json = json.dumps(options, sort_keys=True)
        return [Task(**row) for row in _generate_cached(seed, options_json)]

    def build_messages(self, task: Task) -> dict[str, Any]:
        task_type = str(task.meta.get("type", ""))
        if task_type == "persistence":
            return {"messages": list(task.meta["messages"])}
        if task_type == "adherence":
            return {
                "messages": [
                    {"role": "system", "content": str(task.meta["system_prompt"])},
                    {"role": "user", "content": task.prompt or ""},
                ]
            }
        payload: dict[str, Any] = {
            "messages": [
                {"role": "system", "content": "Follow all formatting and schema instructions."},
                {"role": "user", "content": task.prompt or ""},
            ]
        }
        if task_type == "json" and task.meta.get("variant") == "rf":
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": str(task.meta.get("kind", "record")),
                    "strict": True,
                    "schema": task.meta["schema"],
                },
            }
        return payload

    def grade(self, task: Task, completion: Completion) -> Grade:
        return grade_task(task, completion)
