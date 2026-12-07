"""S4 family: Zebra-style logic grids with propagation solver and minimal clues."""

from __future__ import annotations

import random
from typing import Any

from s4_reasoning.families._types import Instance

_LEVEL_PARAMS: dict[int, tuple[int, int]] = {
    # level: (n_positions, n_attrs)
    1: (3, 3),
    2: (4, 4),
    3: (5, 4),
    4: (5, 5),
    5: (6, 5),
}

_ATTR_POOL: list[tuple[str, tuple[str, ...]]] = [
    ("name", ("Alice", "Bram", "Clara", "Darius", "Elena", "Felix")),
    ("color", ("amber", "cobalt", "crimson", "emerald", "ivory", "slate")),
    ("pet", ("canary", "ferret", "gecko", "hedgehog", "iguana", "rabbit")),
    ("drink", ("cider", "coffee", "espresso", "matcha", "oatmilk", "tea")),
    ("instrument", ("cello", "flute", "harp", "oboe", "piano", "violin")),
]


def _propagate(
    n_pos: int,
    attrs: dict[str, list[str]],
    clues: list[dict[str, Any]],
    dom: dict[str, list[set[str]]],
) -> bool:
    """Propagate domains to fixed point; return False on contradiction."""
    changed = True
    while changed:
        changed = False
        # 1. Alldiff within each attribute
        for a, vals in attrs.items():
            # Singleton elimination
            fixed: dict[str, int] = {}
            for p in range(n_pos):
                if not dom[a][p]:
                    return False
                if len(dom[a][p]) == 1:
                    v = next(iter(dom[a][p]))
                    if v in fixed:
                        return False
                    fixed[v] = p
            for v, p_fixed in fixed.items():
                for p in range(n_pos):
                    if p != p_fixed and v in dom[a][p]:
                        dom[a][p].remove(v)
                        if not dom[a][p]:
                            return False
                        changed = True
            # Hidden singles: value only possible in 1 position
            for v in vals:
                positions = [p for p in range(n_pos) if v in dom[a][p]]
                if not positions:
                    return False
                if len(positions) == 1:
                    p0 = positions[0]
                    if len(dom[a][p0]) > 1:
                        dom[a][p0] = {v}
                        changed = True

        # 2. Clue propagation
        for c in clues:
            kind = c["kind"]
            if kind == "pos_eq":
                p, a, v = int(c["pos"]), str(c["attr"]), str(c["val"])
                if v not in dom[a][p]:
                    return False
                if len(dom[a][p]) > 1:
                    dom[a][p] = {v}
                    changed = True
            elif kind == "eq":
                a1, v1, a2, v2 = str(c["a1"]), str(c["v1"]), str(c["a2"]), str(c["v2"])
                for p in range(n_pos):
                    has1 = v1 in dom[a1][p]
                    has2 = v2 in dom[a2][p]
                    if has1 and not has2:
                        dom[a1][p].remove(v1)
                        if not dom[a1][p]:
                            return False
                        changed = True
                    elif has2 and not has1:
                        dom[a2][p].remove(v2)
                        if not dom[a2][p]:
                            return False
                        changed = True
            elif kind == "neq":
                a1, v1, a2, v2 = str(c["a1"]), str(c["v1"]), str(c["a2"]), str(c["v2"])
                for p in range(n_pos):
                    if len(dom[a1][p]) == 1 and v1 in dom[a1][p] and v2 in dom[a2][p]:
                        dom[a2][p].remove(v2)
                        if not dom[a2][p]:
                            return False
                        changed = True
                    if len(dom[a2][p]) == 1 and v2 in dom[a2][p] and v1 in dom[a1][p]:
                        dom[a1][p].remove(v1)
                        if not dom[a1][p]:
                            return False
                        changed = True
            elif kind == "next_to":
                a1, v1, a2, v2 = str(c["a1"]), str(c["v1"]), str(c["a2"]), str(c["v2"])
                p1s = [p for p in range(n_pos) if v1 in dom[a1][p]]
                p2s = [p for p in range(n_pos) if v2 in dom[a2][p]]
                for p in p1s:
                    if not any(abs(p - q) == 1 for q in p2s):
                        dom[a1][p].remove(v1)
                        if not dom[a1][p]:
                            return False
                        changed = True
                for q in p2s:
                    if not any(abs(p - q) == 1 for p in p1s):
                        dom[a2][q].remove(v2)
                        if not dom[a2][q]:
                            return False
                        changed = True
            elif kind == "left_of":
                a1, v1, a2, v2 = str(c["a1"]), str(c["v1"]), str(c["a2"]), str(c["v2"])
                p1s = [p for p in range(n_pos) if v1 in dom[a1][p]]
                p2s = [p for p in range(n_pos) if v2 in dom[a2][p]]
                if not p1s or not p2s:
                    return False
                max_p2 = max(p2s)
                min_p1 = min(p1s)
                for p in p1s:
                    if p >= max_p2:
                        dom[a1][p].remove(v1)
                        if not dom[a1][p]:
                            return False
                        changed = True
                for q in p2s:
                    if q <= min_p1:
                        dom[a2][q].remove(v2)
                        if not dom[a2][q]:
                            return False
                        changed = True
            elif kind == "imm_left":
                a1, v1, a2, v2 = str(c["a1"]), str(c["v1"]), str(c["a2"]), str(c["v2"])
                p1s = [p for p in range(n_pos) if v1 in dom[a1][p]]
                p2s = [p for p in range(n_pos) if v2 in dom[a2][p]]
                for p in p1s:
                    if (p + 1) not in p2s:
                        dom[a1][p].remove(v1)
                        if not dom[a1][p]:
                            return False
                        changed = True
                for q in p2s:
                    if (q - 1) not in p1s:
                        dom[a2][q].remove(v2)
                        if not dom[a2][q]:
                            return False
                        changed = True
    return True


def enumerate_solutions(spec: dict[str, Any], cap: int = 2) -> list[dict[str, list[str]]]:
    """Enumerate complete logic-grid assignments, capped at `cap`."""
    n_pos = int(spec["n_pos"])
    attrs: dict[str, list[str]] = {str(k): [str(v) for v in vs] for k, vs in spec["attrs"].items()}
    clues: list[dict[str, Any]] = list(spec["clues"])

    init_dom: dict[str, list[set[str]]] = {
        a: [set(vals) for _ in range(n_pos)] for a, vals in attrs.items()
    }
    solutions: list[dict[str, list[str]]] = []

    def search(dom: dict[str, list[set[str]]]) -> None:
        if len(solutions) >= cap:
            return
        if not _propagate(n_pos, attrs, clues, dom):
            return
        # Find unassigned cell with smallest domain (> 1)
        best: tuple[int, str, int] | None = None
        for a in sorted(attrs):
            for p in range(n_pos):
                sz = len(dom[a][p])
                if sz > 1 and (best is None or sz < best[0]):
                    best = (sz, a, p)
        if best is None:
            sol = {a: [next(iter(dom[a][p])) for p in range(n_pos)] for a in sorted(attrs)}
            solutions.append(sol)
            return
        _, a_pick, p_pick = best
        for val in sorted(dom[a_pick][p_pick]):
            nxt = {a: [set(s) for s in dom[a]] for a in dom}
            nxt[a_pick][p_pick] = {val}
            search(nxt)
            if len(solutions) >= cap:
                return

    search(init_dom)
    return solutions


def _render_clue(c: dict[str, Any]) -> str:
    kind = c["kind"]
    if kind == "pos_eq":
        return f"Position {int(c['pos']) + 1} has {c['attr']} = {c['val']}."
    if kind == "eq":
        return f"The person with {c['a1']} = {c['v1']} has {c['a2']} = {c['v2']}."
    if kind == "neq":
        return f"The person with {c['a1']} = {c['v1']} does not have {c['a2']} = {c['v2']}."
    if kind == "next_to":
        return (
            f"The person with {c['a1']} = {c['v1']} is immediately next to "
            f"the person with {c['a2']} = {c['v2']}."
        )
    if kind == "left_of":
        return (
            f"The person with {c['a1']} = {c['v1']} is in a strictly lower position "
            f"than the person with {c['a2']} = {c['v2']}."
        )
    if kind == "imm_left":
        return (
            f"The person with {c['a1']} = {c['v1']} is immediately to the left of "
            f"(position one less than) the person with {c['a2']} = {c['v2']}."
        )
    raise ValueError(f"unknown clue kind: {kind}")


def generate(rng: random.Random, level: int) -> Instance:
    """Generate a Zebra-style logic grid with minimal clues and a unique solution."""
    n_pos, n_attrs = _LEVEL_PARAMS[level]
    chosen_attrs = _ATTR_POOL[:n_attrs]
    attrs: dict[str, list[str]] = {name: list(vals[:n_pos]) for name, vals in chosen_attrs}
    attr_names = [name for name, _ in chosen_attrs]

    for _ in range(200):
        grid: dict[str, list[str]] = {}
        for a, vals in attrs.items():
            perm = list(vals)
            rng.shuffle(perm)
            grid[a] = perm

        # Pool of true clues: strong relational clues first, then pos_eq, then neq sample
        strong_clues: list[dict[str, Any]] = []
        pos_clues: list[dict[str, Any]] = []
        neq_clues: list[dict[str, Any]] = []

        for p in range(n_pos):
            for a in attr_names:
                pos_clues.append({"kind": "pos_eq", "pos": p, "attr": a, "val": grid[a][p]})
        for p in range(n_pos):
            for i, a1 in enumerate(attr_names):
                for a2 in attr_names[i + 1 :]:
                    strong_clues.append(
                        {"kind": "eq", "a1": a1, "v1": grid[a1][p], "a2": a2, "v2": grid[a2][p]}
                    )
        if level >= 2:
            for p in range(n_pos - 1):
                a1 = rng.choice(attr_names)
                a2 = rng.choice(attr_names)
                strong_clues.append(
                    {
                        "kind": "imm_left",
                        "a1": a1,
                        "v1": grid[a1][p],
                        "a2": a2,
                        "v2": grid[a2][p + 1],
                    }
                )
                strong_clues.append(
                    {
                        "kind": "next_to",
                        "a1": a1,
                        "v1": grid[a1][p],
                        "a2": a2,
                        "v2": grid[a2][p + 1],
                    }
                )
            for p in range(n_pos):
                for q in range(p + 1, n_pos):
                    a1 = rng.choice(attr_names)
                    a2 = rng.choice(attr_names)
                    strong_clues.append(
                        {
                            "kind": "left_of",
                            "a1": a1,
                            "v1": grid[a1][p],
                            "a2": a2,
                            "v2": grid[a2][q],
                        }
                    )
        for p in range(n_pos):
            a1, a2 = rng.sample(attr_names, 2)
            q = rng.choice([x for x in range(n_pos) if x != p])
            neq_clues.append(
                {"kind": "neq", "a1": a1, "v1": grid[a1][p], "a2": a2, "v2": grid[a2][q]}
            )

        rng.shuffle(strong_clues)
        rng.shuffle(pos_clues)
        rng.shuffle(neq_clues)
        if level == 1:
            candidates = pos_clues + strong_clues + neq_clues
        else:
            candidates = strong_clues + neq_clues + pos_clues

        # Incrementally add clues that actually reduce the domain (skipping redundant ones)
        dom: dict[str, list[set[str]]] = {
            a: [set(vals) for _ in range(n_pos)] for a, vals in attrs.items()
        }
        clues: list[dict[str, Any]] = []
        for c in candidates:
            trial_clues = [*clues, c]
            trial_dom = {a: [set(s) for s in dom[a]] for a in dom}
            if not _propagate(n_pos, attrs, trial_clues, trial_dom):
                continue
            if trial_dom != dom or len(clues) < n_pos * 2:
                clues = trial_clues
                dom = trial_dom
                if all(len(dom[a][p]) == 1 for a in attrs for p in range(n_pos)):
                    break

        spec_full: dict[str, Any] = {
            "family": "logic_grid",
            "level": level,
            "n_pos": n_pos,
            "attrs": attrs,
            "clues": clues,
        }
        if len(enumerate_solutions(spec_full, cap=2)) != 1:
            # Top up with remaining pos_clues if propagation alone wasn't enough
            for c in pos_clues:
                if c in clues:
                    continue
                clues.append(c)
                if (
                    len(
                        enumerate_solutions({"n_pos": n_pos, "attrs": attrs, "clues": clues}, cap=2)
                    )
                    == 1
                ):
                    break
            else:
                continue

        # Greedily drop redundant clues (only keep clues that preserve propagation-fast uniqueness)
        i = 0
        while i < len(clues):
            reduced = clues[:i] + clues[i + 1 :]
            # Quick check: if propagation solves it uniquely, it's definitely unique (and fast!)
            r_dom = {a: [set(vals) for _ in range(n_pos)] for a, vals in attrs.items()}
            if _propagate(n_pos, attrs, reduced, r_dom) and all(
                len(r_dom[a][p]) == 1 for a in attrs for p in range(n_pos)
            ):
                clues = reduced
            else:
                i += 1

        spec: dict[str, Any] = {
            "family": "logic_grid",
            "level": level,
            "n_pos": n_pos,
            "attrs": attrs,
            "clues": clues,
        }
        sols = enumerate_solutions(spec, cap=2)
        if len(sols) != 1:
            continue

        # Ask for a person's name given a non-name attribute value
        ask_attr = rng.choice([a for a in attr_names if a != "name"])
        ask_pos = rng.randrange(n_pos)
        ask_val = sols[0][ask_attr][ask_pos]
        ans_name = sols[0]["name"][ask_pos]

        attr_lines = "\n".join(f"  {a}: {', '.join(vals)}" for a, vals in attrs.items())
        clue_lines = "\n".join(f"{idx + 1}. {_render_clue(c)}" for idx, c in enumerate(clues))
        prompt_body = (
            f"Logic Grid (Level {level}, {n_pos} positions numbered 1..{n_pos} left to right):\n"
            f"Each position has exactly one value from each attribute:\n{attr_lines}\n\n"
            f"Clues:\n{clue_lines}\n\n"
            f"Who (which name) has {ask_attr} = {ask_val}?"
        )
        return Instance(
            prompt_body=prompt_body,
            spec=spec,
            answer=ans_name,
            answer_kind="name",
            difficulty_metric=float(n_pos * n_attrs + len(clues)),
        )

    raise RuntimeError(f"logic_grid: failed to generate unique instance at level {level}")
