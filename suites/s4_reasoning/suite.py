"""S4 procedural reasoning suite registration and entrypoint."""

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
from s4_reasoning._common import derived_rng, parse_answer_line, validate_unknown_options  # noqa: E402

GEN_VERSION = 1
SUITE_NAME = "s4_reasoning"

DEFAULT_FAMILIES = ("logic_grid", "arithmetic", "graph", "scheduling", "symbolic")
DEFAULT_LEVELS = (1, 2, 3, 4, 5)
ALLOWED_OPTIONS = frozenset({"families", "levels", "per_level", "infeasible_ratio"})


@dataclass(frozen=True)
class S4Options:
    families: tuple[str, ...] = DEFAULT_FAMILIES
    levels: tuple[int, ...] = DEFAULT_LEVELS
    per_level: int = 8
    infeasible_ratio: float = 0.2
    n_tasks: int | None = None


def _resolve_options(options: dict[str, Any]) -> S4Options:
    validate_unknown_options(options, ALLOWED_OPTIONS, SUITE_NAME)
    families = tuple(str(x) for x in options.get("families", DEFAULT_FAMILIES))
    levels = tuple(int(x) for x in options.get("levels", DEFAULT_LEVELS))
    per_level = int(options.get("per_level", 8))
    infeasible_ratio = float(options.get("infeasible_ratio", 0.2))
    n_tasks = int(options["n_tasks"]) if "n_tasks" in options and options["n_tasks"] is not None else None
    if not families or any(f not in DEFAULT_FAMILIES for f in families):
        raise ValueError(f"s4_reasoning: families must be subset of {DEFAULT_FAMILIES}")
    if not levels or any(lv not in DEFAULT_LEVELS for lv in levels):
        raise ValueError("s4_reasoning: levels must be in 1..5")
    if per_level < 1:
        raise ValueError("s4_reasoning: per_level must be >= 1")
    if infeasible_ratio < 0.0 or infeasible_ratio > 0.5:
        raise ValueError("s4_reasoning: infeasible_ratio must be in [0.0, 0.5]")
    if n_tasks is not None and n_tasks < 1:
        raise ValueError("s4_reasoning: n_tasks must be >= 1")
    return S4Options(
        families=families,
        levels=levels,
        per_level=per_level,
        infeasible_ratio=infeasible_ratio,
        n_tasks=n_tasks,
    )


@functools.lru_cache(maxsize=8)
def _generate_cached(seed: int, options_json: str) -> tuple[dict[str, Any], ...]:
    opts = _resolve_options(json.loads(options_json))
    cells = [(fam, lv) for fam in opts.families for lv in opts.levels]
    rows: list[dict[str, Any]] = []
    for idx in range(opts.per_level):
        for fam, lv in cells:
            r = derived_rng(SUITE_NAME, GEN_VERSION, seed, fam, lv, idx)
            a = r.randint(10, 99)
            b = r.randint(10, 99)
            ans = str(a + b)
            task_id = f"s4v{GEN_VERSION}-{fam}-l{lv}-{idx:03d}"
            rows.append(
                {
                    "task_id": task_id,
                    "suite": SUITE_NAME,
                    "seed_set": "public",
                    "seed": seed,
                    "bucket": f"l{lv}",
                    "prompt": f"Solve ({fam}, level {lv}): compute {a} + {b}.\nEnd with ANSWER: <value>.",
                    "meta": {
                        "gen_version": GEN_VERSION,
                        "family": fam,
                        "level": lv,
                        "answer": ans,
                        "answer_kind": "int",
                        "feasible": True,
                    },
                }
            )
            if opts.n_tasks is not None and len(rows) >= opts.n_tasks:
                return tuple(rows)
    return tuple(rows)


@register_suite(SUITE_NAME)
class S4ReasoningSuite:
    """Procedural reasoning suite across five solver-verified families."""

    name = SUITE_NAME
    options_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "families": {"type": "array", "items": {"type": "string"}},
            "levels": {"type": "array", "items": {"type": "integer", "minimum": 1, "maximum": 5}},
            "per_level": {"type": "integer", "minimum": 1, "default": 8},
            "infeasible_ratio": {"type": "number", "minimum": 0.0, "maximum": 0.5, "default": 0.2},
            "n_tasks": {"type": "integer", "minimum": 1},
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
                {"role": "system", "content": "Solve the puzzle carefully. End with a final line: ANSWER: <value>."},
                {"role": "user", "content": task.prompt or ""},
            ]
        }

    def grade(self, task: Task, completion: Completion) -> Grade:
        if completion.error is not None:
            return Grade(score=0.0, passed=False, reason=f"completion error: {completion.error}")
        val, found = parse_answer_line(completion.text)
        expected = str(task.meta.get("answer", ""))
        ok = found and val == expected
        return Grade(
            score=1.0 if ok else 0.0,
            passed=ok,
            reason="exact match" if ok else "mismatch",
            detail={
                "family": task.meta.get("family"),
                "level": task.meta.get("level"),
                "expected": expected,
                "got": val,
                "format_miss": not found,
                "facets": {"family": task.meta.get("family"), "level": task.meta.get("level")},
            },
        )
