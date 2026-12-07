"""Deterministic, exception-safe grader for S4 procedural reasoning."""

from __future__ import annotations

import re
from typing import Any

from crucible.schema import Completion, Grade, Task
from s4_reasoning._common import normalize_text, parse_numeric
from s4_reasoning.answer import extract_answer

_LIST_SEP_RE = re.compile(r"\s*(?:,|→|->|\s)\s*")


def _normalize_list(text: str) -> list[str]:
    parts = [normalize_text(p) for p in _LIST_SEP_RE.split(text.strip()) if p.strip()]
    return [p for p in parts if p]


def grade_task(task: Task, completion: Completion) -> Grade:
    """Grade an S4 task completion. Never raises."""
    try:
        if completion.error is not None:
            return Grade(
                score=0.0,
                passed=False,
                reason=f"completion error: {completion.error}",
                rules=[{"text": "no completion error", "passed": False}],
                detail={
                    "family": task.meta.get("family"),
                    "level": task.meta.get("level"),
                    "expected": task.meta.get("answer"),
                    "got": None,
                    "format_miss": False,
                    "facets": {
                        "family": task.meta.get("family"),
                        "level": task.meta.get("level"),
                        "feasible": task.meta.get("feasible", True),
                    },
                },
            )

        expected = str(task.meta.get("answer", ""))
        answer_kind = str(task.meta.get("answer_kind", "string"))
        feasible = bool(task.meta.get("feasible", True))
        known_names: list[str] | None = None
        spec = task.meta.get("spec")
        if isinstance(spec, dict) and "attrs" in spec and "name" in spec["attrs"]:
            known_names = [str(x) for x in spec["attrs"]["name"]]

        got_raw, format_miss = extract_answer(completion.text, answer_kind, known_names)

        ok = False
        if got_raw is not None:
            if not feasible:
                norm_got = normalize_text(got_raw)
                # Explicit IMPOSSIBLE on ANSWER: line or fallback NONE/NO VALID SCHEDULE
                if not format_miss:
                    ok = norm_got == "impossible"
                else:
                    ok = norm_got in {"impossible", "none", "no valid schedule"}
            elif answer_kind == "int":
                d_exp = parse_numeric(expected)
                d_got = parse_numeric(got_raw)
                ok = d_exp is not None and d_got is not None and d_exp == d_got
            elif answer_kind == "list_ordered":
                ok = _normalize_list(got_raw) == _normalize_list(expected)
            elif answer_kind == "string":
                ok = got_raw.strip() == expected.strip()
            else:
                ok = normalize_text(got_raw) == normalize_text(expected)

        return Grade(
            score=1.0 if ok else 0.0,
            passed=ok,
            reason="exact match" if ok else f"expected {expected!r}, got {got_raw!r}",
            rules=[{"text": "matches solver answer", "passed": ok}],
            detail={
                "family": task.meta.get("family"),
                "level": task.meta.get("level"),
                "expected": expected,
                "got": got_raw,
                "format_miss": format_miss,
                "facets": {
                    "family": task.meta.get("family"),
                    "level": task.meta.get("level"),
                    "feasible": feasible,
                },
            },
        )
    except Exception as exc:  # pragma: no cover - defensive guard
        return Grade(
            score=0.0,
            passed=False,
            reason=f"grader_internal:{type(exc).__name__}",
            detail={"grader_exception": str(exc)},
        )
