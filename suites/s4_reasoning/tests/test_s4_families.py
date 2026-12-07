"""S4 family uniqueness, independent solver, infeasibility, and difficulty tests."""

from __future__ import annotations

import ast
import math
import sys
from pathlib import Path

import pytest

_SUITES_DIR = str(Path(__file__).resolve().parent.parent.parent)
if _SUITES_DIR not in sys.path:
    sys.path.insert(0, _SUITES_DIR)

from s4_independent_solvers import solve_independent  # noqa: E402
from s4_reasoning.families import (  # noqa: E402
    arithmetic,
    graph,
    logic_grid,
    scheduling,
    symbolic,
)
from s4_reasoning.suite import S4ReasoningSuite  # noqa: E402


def test_s4_independent_solvers_no_production_imports() -> None:
    """AST scan: s4_independent_solvers.py must not import anything from s4_reasoning."""
    path = Path(__file__).resolve().parent / "s4_independent_solvers.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("s4_reasoning"), alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("s4_reasoning"), node.module


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_s4_all_families_levels_unique_by_independent_solver(seed: int) -> None:
    """R-3 & R-7: independent complete-solution count is 1 (or 0 for infeasible scheduling)."""
    suite = S4ReasoningSuite()
    tasks = suite.generate(seed, 0, {})
    assert len(tasks) == 200
    for task in tasks:
        spec = task.meta["spec"]
        feasible = task.meta["feasible"]
        sols = solve_independent(spec, cap=2)
        if feasible:
            assert len(sols) == 1, f"{task.task_id}: expected 1 solution, got {len(sols)}"
        else:
            assert task.meta["family"] == "scheduling"
            assert task.meta["answer"] == "IMPOSSIBLE"
            assert len(sols) == 0, (
                f"{task.task_id}: infeasible expected 0 solutions, got {len(sols)}"
            )


def test_s4_uniqueness_filter_rejects_multi_solution_with_stable_queried_value() -> None:
    """Hand-built 2-solution instances with stable queried value are rejected (len == 2)."""
    # 1. Logic grid: position 1 is fixed, positions 2 & 3 can swap color/pet together
    grid_spec = {
        "family": "logic_grid",
        "level": 1,
        "n_pos": 3,
        "attrs": {
            "name": ["Alice", "Bram", "Clara"],
            "color": ["amber", "cobalt", "crimson"],
            "pet": ["canary", "ferret", "gecko"],
        },
        "clues": [
            {"kind": "pos_eq", "pos": 0, "attr": "name", "val": "Alice"},
            {"kind": "pos_eq", "pos": 0, "attr": "color", "val": "amber"},
            {"kind": "pos_eq", "pos": 0, "attr": "pet", "val": "canary"},
            {"kind": "pos_eq", "pos": 1, "attr": "name", "val": "Bram"},
            {"kind": "pos_eq", "pos": 2, "attr": "name", "val": "Clara"},
            {"kind": "eq", "a1": "color", "v1": "cobalt", "a2": "pet", "v2": "ferret"},
        ],
    }
    assert len(logic_grid.enumerate_solutions(grid_spec, cap=2)) == 2
    assert len(solve_independent(grid_spec, cap=2)) == 2

    # 2. Scheduling: M1 is fixed in slot 1, M2 and M3 can swap slots 2 and 3
    sched_spec = {
        "family": "scheduling",
        "level": 1,
        "meetings": ["M1", "M2", "M3"],
        "n_slots": 3,
        "n_rooms": 1,
        "available": {"M1": [1], "M2": [2, 3], "M3": [2, 3]},
        "before": [],
        "not_same_slot": [],
        "room_fixed": {},
    }
    assert len(scheduling.enumerate_solutions(sched_spec, cap=2)) == 2
    assert len(solve_independent(sched_spec, cap=2)) == 2

    # 3. Graph: two equal-weight shortest paths A->B->D and A->C->D of weight 5
    graph_spec = {
        "family": "graph",
        "level": 1,
        "subtype": "shortest_path",
        "nodes": ["A", "B", "C", "D"],
        "edges": [["A", "B", 2], ["B", "D", 3], ["A", "C", 2], ["C", "D", 3]],
        "start": "A",
        "end": "D",
    }
    assert len(graph.enumerate_solutions(graph_spec, cap=2)) == 2
    assert len(solve_independent(graph_spec, cap=2)) == 2


def test_s4_scheduling_infeasibility_counts_and_validation() -> None:
    """R-7: ceil(infeasible_ratio * per_level) infeasible per level; 0 disables; >0.5 raises."""
    suite = S4ReasoningSuite()
    tasks = suite.generate(1, 0, {})
    for lv in (1, 2, 3, 4, 5):
        sched_lv = [t for t in tasks if t.meta["family"] == "scheduling" and t.meta["level"] == lv]
        infeas = [t for t in sched_lv if not t.meta["feasible"]]
        assert len(infeas) == math.ceil(0.2 * 8) == 2

    no_infeas = suite.generate(1, 0, {"families": ["scheduling"], "infeasible_ratio": 0.0})
    assert all(t.meta["feasible"] for t in no_infeas)
    assert all(t.meta["answer"] != "IMPOSSIBLE" for t in no_infeas)

    with pytest.raises(ValueError, match="infeasible_ratio"):
        suite.generate(1, 0, {"infeasible_ratio": 0.6})


def test_s4_difficulty_metrics_strictly_increase_with_level() -> None:
    """Automated proxy: mean difficulty_metric strictly increases from level 1 to level 5."""
    suite = S4ReasoningSuite()
    tasks = suite.generate(1, 0, {})
    for fam in ("symbolic", "arithmetic", "graph", "scheduling", "logic_grid"):
        means: list[float] = []
        for lv in (1, 2, 3, 4, 5):
            vals = [
                float(t.meta["difficulty_metric"])
                for t in tasks
                if t.meta["family"] == fam and t.meta["level"] == lv
            ]
            means.append(sum(vals) / len(vals))
        assert all(means[i] < means[i + 1] for i in range(4)), f"{fam}: {means}"


def test_s4_production_solvers_agree_with_answers() -> None:
    """Smoke check that production enumerate_solutions matches meta.answer across all families."""
    suite = S4ReasoningSuite()
    tasks = suite.generate(1, 0, {"per_level": 2})
    for t in tasks:
        spec = t.meta["spec"]
        fam = t.meta["family"]
        if fam == "symbolic":
            assert symbolic.enumerate_solutions(spec, cap=2)[0][-1] == t.meta["answer"]
        elif fam == "arithmetic":
            assert str(arithmetic.enumerate_solutions(spec, cap=2)[0]) == t.meta["answer"]
        elif fam == "graph":
            sols = graph.enumerate_solutions(spec, cap=2)
            assert len(sols) == 1
        elif fam == "scheduling":
            sols = scheduling.enumerate_solutions(spec, cap=2)
            assert len(sols) == (1 if t.meta["feasible"] else 0)
        elif fam == "logic_grid":
            assert len(logic_grid.enumerate_solutions(spec, cap=2)) == 1
