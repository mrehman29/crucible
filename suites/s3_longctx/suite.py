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

from s3_longctx._common import validate_unknown_options  # noqa: E402
from s3_longctx.generator import generate_task_row  # noqa: E402
from s3_longctx.grader import grade_task  # noqa: E402
from s3_longctx.render import render_messages  # noqa: E402
from s3_longctx.tokens import TokenCalibration  # noqa: E402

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
    filler_mix: tuple[tuple[str, float], ...] = tuple(sorted(DEFAULT_FILLER_MIX.items()))
    length_tolerance: float = 0.03
    token_calibration: TokenCalibration = TokenCalibration()
    max_tokens_budget: int | None = None
    allow_overflow: bool | None = None


def _resolve_options(options: dict[str, Any]) -> S3Options:
    validate_unknown_options(options, ALLOWED_OPTIONS, SUITE_NAME)
    lengths = tuple(int(x) for x in options.get("lengths", DEFAULT_LENGTHS))
    depths = tuple(int(x) for x in options.get("depths", DEFAULT_DEPTHS))
    types = tuple(str(x) for x in options.get("types", DEFAULT_TYPES))
    per_cell = int(options.get("per_cell", 4))
    n_tasks = (
        int(options["n_tasks"]) if "n_tasks" in options and options["n_tasks"] is not None else None
    )
    length_tolerance = float(options.get("length_tolerance", 0.03))
    raw_mix = options.get("filler_mix", DEFAULT_FILLER_MIX)
    filler_mix = {str(k): float(v) for k, v in raw_mix.items()}
    cal = TokenCalibration.from_option(options.get("token_calibration"))
    max_tokens_budget = (
        int(options["max_tokens_budget"])
        if "max_tokens_budget" in options and options["max_tokens_budget"] is not None
        else None
    )
    allow_overflow = (
        bool(options["allow_overflow"])
        if "allow_overflow" in options and options["allow_overflow"] is not None
        else None
    )

    if not lengths or any(x <= 0 for x in lengths):
        raise ValueError("s3_longctx: lengths must be non-empty positive integers")
    if not depths or any(d < 0 or d > 100 for d in depths):
        raise ValueError("s3_longctx: depths must be in [0, 100]")
    if not types or any(t not in DEFAULT_TYPES for t in types):
        raise ValueError(f"s3_longctx: types must be subset of {DEFAULT_TYPES}")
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
        filler_mix=tuple(sorted(filler_mix.items())),
        length_tolerance=length_tolerance,
        token_calibration=cal,
        max_tokens_budget=max_tokens_budget,
        allow_overflow=allow_overflow,
    )


@functools.lru_cache(maxsize=8)
def _generate_cached(seed: int, options_json: str) -> tuple[dict[str, Any], ...]:
    opts = _resolve_options(json.loads(options_json))
    cells = [
        (t, length, depth, d_pos)
        for t in opts.types
        for length in opts.lengths
        for d_pos, depth in enumerate(opts.depths)
    ]
    rows: list[dict[str, Any]] = []
    for idx in range(opts.per_cell):
        for t, length, depth, d_pos in cells:
            agg_idx = idx * len(opts.depths) + d_pos if t == "aggregation" else idx
            row = generate_task_row(
                SUITE_NAME,
                GEN_VERSION,
                seed,
                t,
                length,
                depth,
                idx,
                filler_mix=dict(opts.filler_mix),
                length_tolerance=opts.length_tolerance,
                cal=opts.token_calibration,
                max_tokens_budget=opts.max_tokens_budget,
                allow_overflow=opts.allow_overflow,
                task_id_idx=agg_idx,
            )
            rows.append(row)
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
            "filler_mix": {"type": "object"},
            "length_tolerance": {"type": "number", "exclusiveMinimum": 0, "maximum": 0.03},
            "token_calibration": {"type": "object"},
        },
        "additionalProperties": False,
    }

    def generate(self, seed: int, n: int, options: dict[str, Any]) -> list[Task]:
        _ = n
        options_json = json.dumps(options, sort_keys=True)
        return [Task(**row) for row in _generate_cached(seed, options_json)]

    def build_messages(self, task: Task) -> dict[str, Any]:
        msgs, _ = render_messages(task.meta["recipe"])
        return {"messages": msgs}

    def grade(self, task: Task, completion: Completion) -> Grade:
        return grade_task(task, completion)
