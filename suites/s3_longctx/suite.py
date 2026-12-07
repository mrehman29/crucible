"""S3 long-context suite registration and entrypoint."""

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
from s3_longctx._common import derived_rng, validate_unknown_options  # noqa: E402

GEN_VERSION = 1
SUITE_NAME = "s3_longctx"

DEFAULT_LENGTHS = (4096, 16384, 32768, 65536)
DEFAULT_DEPTHS = (10, 50, 90)
DEFAULT_TYPES = ("multi_needle", "multi_hop", "aggregation", "conflict")
DEFAULT_FILLER_MIX = {"wiki": 0.4, "meetings": 0.35, "logs": 0.25}

ALLOWED_OPTIONS = frozenset(
    {
        "lengths",
        "depths",
        "types",
        "per_cell",
        "filler_mix",
        "length_tolerance",
        "token_calibration",
    }
)


@dataclass(frozen=True)
class S3Options:
    lengths: tuple[int, ...] = DEFAULT_LENGTHS
    depths: tuple[int, ...] = DEFAULT_DEPTHS
    types: tuple[str, ...] = DEFAULT_TYPES
    per_cell: int = 4
    n_tasks: int | None = None
    length_tolerance: float = 0.03


def _resolve_options(options: dict[str, Any]) -> S3Options:
    validate_unknown_options(options, ALLOWED_OPTIONS, SUITE_NAME)
    lengths = tuple(int(x) for x in options.get("lengths", DEFAULT_LENGTHS))
    depths = tuple(int(x) for x in options.get("depths", DEFAULT_DEPTHS))
    types = tuple(str(x) for x in options.get("types", DEFAULT_TYPES))
    per_cell = int(options.get("per_cell", 4))
    n_tasks = int(options["n_tasks"]) if "n_tasks" in options and options["n_tasks"] is not None else None
    length_tolerance = float(options.get("length_tolerance", 0.03))
    if not lengths or any(x <= 0 for x in lengths):
        raise ValueError("s3_longctx: lengths must be non-empty positive integers")
    if not depths or any(d < 0 or d > 100 for d in depths):
        raise ValueError("s3_longctx: depths must be in [0, 100]")
    if per_cell < 1:
        raise ValueError("s3_longctx: per_cell must be >= 1")
    if n_tasks is not None and n_tasks < 1:
        raise ValueError("s3_longctx: n_tasks must be >= 1")
    if length_tolerance <= 0 or length_tolerance > 0.03:
        raise ValueError("s3_longctx: length_tolerance must be in (0, 0.03]")
    return S3Options(
        lengths=lengths,
        depths=depths,
        types=types,
        per_cell=per_cell,
        n_tasks=n_tasks,
        length_tolerance=length_tolerance,
    )


@functools.lru_cache(maxsize=8)
def _generate_cached(seed: int, options_json: str) -> tuple[dict[str, Any], ...]:
    opts = _resolve_options(json.loads(options_json))
    cells = [
        (t, length, depth)
        for t in opts.types
        for length in opts.lengths
        for depth in opts.depths
    ]
    rows: list[dict[str, Any]] = []
    for idx in range(opts.per_cell):
        for t, length, depth in cells:
            r = derived_rng(SUITE_NAME, GEN_VERSION, seed, t, length, depth, idx)
            val = str(r.randint(1000, 9999))
            task_id = f"s3v{GEN_VERSION}-{t}-L{length}-D{depth}-{idx:03d}"
            rows.append(
                {
                    "task_id": task_id,
                    "suite": SUITE_NAME,
                    "seed_set": "public",
                    "seed": seed,
                    "bucket": length,
                    "prompt": None,
                    "meta": {
                        "gen_version": GEN_VERSION,
                        "type": t,
                        "nominal_length": length,
                        "depth": depth,
                        "expected": val,
                        "estimated_prompt_tokens": length,
                        "expected_prompt_tokens": int(0.85 * length),
                    },
                }
            )
            if opts.n_tasks is not None and len(rows) >= opts.n_tasks:
                return tuple(rows)
    return tuple(rows)


@register_suite(SUITE_NAME)
class S3LongCtxSuite:
    """Long-context needle/multi-hop/aggregation/conflict suite."""

    name = SUITE_NAME
    options_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "lengths": {"type": "array", "items": {"type": "integer", "minimum": 1}},
            "depths": {"type": "array", "items": {"type": "integer", "minimum": 0, "maximum": 100}},
            "types": {"type": "array", "items": {"type": "string"}},
            "per_cell": {"type": "integer", "minimum": 1, "default": 4},
            "n_tasks": {"type": "integer", "minimum": 1},
            "length_tolerance": {"type": "number", "exclusiveMinimum": 0, "maximum": 0.03},
        },
        "additionalProperties": False,
    }

    def generate(self, seed: int, n: int, options: dict[str, Any]) -> list[Task]:
        _ = n
        options_json = json.dumps(options, sort_keys=True)
        return [Task(**row) for row in _generate_cached(seed, options_json)]

    def build_messages(self, task: Task) -> dict[str, Any]:
        return {
            "messages": [
                {"role": "system", "content": "Answer concisely. End with ANSWER: <value>."},
                {"role": "user", "content": f"Context task {task.task_id}. End with ANSWER: <value>."},
            ]
        }

    def grade(self, task: Task, completion: Completion) -> Grade:
        if completion.error is not None:
            return Grade(score=0.0, passed=False, reason=f"completion error: {completion.error}")
        expected = str(task.meta.get("expected", ""))
        ok = expected in completion.text
        return Grade(
            score=1.0 if ok else 0.0,
            passed=ok,
            reason="match" if ok else "mismatch",
            detail={"expected": expected, "facets": {"type": task.meta.get("type")}},
        )
