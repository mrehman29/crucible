"""S4 grader, ANSWER-line parsing, fallback, and metrics tests."""

from __future__ import annotations

import sys
from pathlib import Path

_SUITES_DIR = str(Path(__file__).resolve().parent.parent.parent)
if _SUITES_DIR not in sys.path:
    sys.path.insert(0, _SUITES_DIR)

from crucible.schema import Completion  # noqa: E402
from s4_reasoning.metrics import accuracy_by_level, facets_from_task_id  # noqa: E402
from s4_reasoning.suite import S4ReasoningSuite  # noqa: E402


def test_s4_answer_line_parsing_and_fallback() -> None:
    """Last ANSWER: line wins; markdown wrapped ok; missing line -> fallback + format_miss."""
    suite = S4ReasoningSuite()
    tasks = suite.generate(1, 0, {})
    arith_task = next(t for t in tasks if t.meta["family"] == "arithmetic")
    ans = arith_task.meta["answer"]

    # Last ANSWER: line wins
    g1 = suite.grade(arith_task, Completion(text=f"ANSWER: 999999\n**ANSWER: {ans}**"))
    assert g1.score == 1.0
    assert g1.passed is True
    assert g1.detail["format_miss"] is False

    # Missing ANSWER: line -> fallback + format_miss=True
    g2 = suite.grade(arith_task, Completion(text=f"Reasoning...\n{ans}"))
    assert g2.score == 1.0
    assert g2.detail["format_miss"] is True

    # Wrong answer with format_miss still scores 0
    g3 = suite.grade(arith_task, Completion(text="Reasoning...\n999999"))
    assert g3.score == 0.0
    assert g3.detail["format_miss"] is True


def test_s4_impossible_grading_feasible_vs_infeasible() -> None:
    """IMPOSSIBLE scores 1.0 only on infeasible scheduling items and 0.0 on feasible ones."""
    suite = S4ReasoningSuite()
    tasks = suite.generate(1, 0, {"families": ["scheduling"]})
    infeas = next(t for t in tasks if not t.meta["feasible"])
    feas = next(t for t in tasks if t.meta["feasible"])

    assert suite.grade(infeas, Completion(text="ANSWER: IMPOSSIBLE")).score == 1.0
    g_fb = suite.grade(infeas, Completion(text="NO VALID SCHEDULE"))
    assert g_fb.score == 1.0
    assert g_fb.detail["format_miss"] is True

    assert suite.grade(feas, Completion(text="ANSWER: IMPOSSIBLE")).score == 0.0
    assert suite.grade(feas, Completion(text=f"ANSWER: {feas.meta['answer']}")).score == 1.0


def test_s4_metrics_helpers() -> None:
    """facets_from_task_id and accuracy_by_level compute per-level accuracy."""
    assert facets_from_task_id("s4v1-logic_grid-l3-005") == {
        "family": "logic_grid",
        "level": 3,
        "idx": 5,
    }
    res = accuracy_by_level(
        [
            {"task_id": "s4v1-symbolic-l1-000", "score": 1.0},
            {"task_id": "s4v1-symbolic-l1-001", "score": 0.0},
            {"task_id": "s4v1-symbolic-l2-000", "score": 1.0},
        ]
    )
    assert res == {1: {"n": 2, "accuracy": 0.5}, 2: {"n": 1, "accuracy": 1.0}}


def test_s4_readme_examples_and_human_timing_table() -> None:
    """§6.3: README has 5 family example headings and L1/L5 timing table for current GEN_VERSION."""
    import re

    from s4_reasoning.suite import GEN_VERSION

    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    for fam in ("logic_grid", "arithmetic", "graph", "scheduling", "symbolic"):
        assert re.search(rf"^###\s+\d+\.\s+.*\(`{fam}`\)", readme, re.MULTILINE), fam

    rows: list[tuple[str, str, int, str, str, int]] = []
    for line in readme.splitlines():
        if line.startswith("| s4v"):
            parts = [p.strip() for p in line.strip("|").split("|")]
            assert len(parts) == 6
            rows.append((parts[0], parts[1], int(parts[2]), parts[3], parts[4], int(parts[5])))

    assert len(rows) == 40
    for fam in ("logic_grid", "arithmetic", "graph", "scheduling", "symbolic"):
        l1 = [r for r in rows if r[1] == fam and r[2] == 1]
        l5 = [r for r in rows if r[1] == fam and r[2] == 5]
        assert len(l1) == 5
        assert len(l5) == 3
        for r in l1:
            assert int(r[3]) < 60
            assert r[5] == GEN_VERSION
        for r in l5:
            assert r[5] == GEN_VERSION
