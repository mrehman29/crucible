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
from s5_ifeval._common import derived_rng, validate_unknown_options  # noqa: E402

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
    constraint_counts = tuple(int(x) for x in options.get("constraint_counts", DEFAULT_CONSTRAINT_COUNTS))
    per_count = int(options.get("per_count", 20))
    json_per_variant = int(options.get("json_per_variant", 30))
    adherence = int(options.get("adherence", 40))
    persistence = int(options.get("persistence", 30))
    json_doc_kinds = tuple(str(x) for x in options.get("json_doc_kinds", DEFAULT_DOC_KINDS))
    n_tasks = int(options["n_tasks"]) if "n_tasks" in options and options["n_tasks"] is not None else None
    if not types:
        raise ValueError("s5_ifeval: types must be non-empty")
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
    rows: list[dict[str, Any]] = []
    # Minimal placeholder for scaffold; replaced in Step 3
    for idx in range(opts.json_per_variant):
        r = derived_rng(SUITE_NAME, GEN_VERSION, seed, "json", idx)
        code = f"INV-{r.randint(100, 999)}"
        schema = {
            "type": "object",
            "properties": {"id": {"type": "string"}},
            "required": ["id"],
            "additionalProperties": False,
        }
        for variant in ("p", "rf"):
            rows.append(
                {
                    "task_id": f"s5v{GEN_VERSION}-json-{variant}-{idx:03d}",
                    "suite": SUITE_NAME,
                    "seed_set": "public",
                    "seed": seed,
                    "bucket": f"json:{variant}",
                    "prompt": f"Extract id from: {code}",
                    "meta": {
                        "gen_version": GEN_VERSION,
                        "type": "json",
                        "variant": variant,
                        "kind": "invoice",
                        "schema": schema,
                        "ground_truth": {"id": code},
                    },
                }
            )
            if opts.n_tasks is not None and len(rows) >= opts.n_tasks:
                return tuple(rows)
    return tuple(rows)


@register_suite(SUITE_NAME)
class S5IFEvalSuite:
    """Instruction following and structured JSON output suite."""

    name = SUITE_NAME
    options_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "types": {"type": "array", "items": {"type": "string"}},
            "n_tasks": {"type": "integer", "minimum": 1},
        },
        "additionalProperties": False,
    }

    def generate(self, seed: int, n: int, options: dict[str, Any]) -> list[Task]:
        _ = n
        options_json = json.dumps(options, sort_keys=True)
        return [Task(**row) for row in _generate_cached(seed, options_json)]

    def build_messages(self, task: Task) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "messages": [
                {"role": "system", "content": "Follow all formatting and schema instructions."},
                {"role": "user", "content": task.prompt or ""},
            ]
        }
        if task.meta.get("type") == "json" and task.meta.get("variant") == "rf":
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
        if completion.error is not None:
            return Grade(score=0.0, passed=False, reason=f"completion error: {completion.error}")
        return Grade(score=1.0, passed=True, reason="ok", detail={"facets": {"type": task.meta.get("type")}})
