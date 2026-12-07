"""Independent S4 solvers for test verification (must NOT import s4_reasoning)."""

from __future__ import annotations

import itertools
import re
from fractions import Fraction
from typing import Any

_ARITH_INIT_RE = re.compile(r"\b(v\d+)\s*=\s*(-?\d+)\b")
_ARITH_STEP_RE = re.compile(
    r"^\s*Step\s+(\d+):\s+(\w+)\s*=\s*(\w+)\s*([+\-*/])\s*(\w+)\.\s*$",
    re.MULTILINE,
)


def solve_symbolic(spec: dict[str, Any], cap: int = 2) -> list[list[str]]:
    """Naive symbolic trace enumerator."""
    s = str(spec["initial"])
    rules = [(str(lhs), str(rhs)) for lhs, rhs in spec["rules"]]
    steps = int(spec["steps"])
    trace = [s]
    for _ in range(steps):
        matches: list[tuple[int, int, str, str]] = []
        for r_idx, (lhs, rhs) in enumerate(rules):
            pos = s.find(lhs)
            if pos != -1:
                matches.append((r_idx, pos, lhs, rhs))
        if not matches:
            return []
        _, pos, lhs, rhs = matches[0]
        s = s[:pos] + rhs + s[pos + len(lhs) :]
        trace.append(s)
    return [trace][:cap]


def solve_arithmetic(spec: dict[str, Any], cap: int = 2) -> list[int]:
    """Independent evaluator parsing rendered quantities from prompt_body."""
    body = str(spec["prompt_body"])
    env: dict[str, Fraction] = {k: Fraction(int(v)) for k, v in _ARITH_INIT_RE.findall(body)}
    last_var: str | None = None
    for _, out_var, a_tok, op, b_tok in _ARITH_STEP_RE.findall(body):
        a_val = env[a_tok]
        b_val = env[b_tok]
        if op == "+":
            env[out_var] = a_val + b_val
        elif op == "-":
            env[out_var] = a_val - b_val
        elif op == "*":
            env[out_var] = a_val * b_val
        elif op == "/":
            if b_val == 0 or a_val % b_val != 0:
                return []
            env[out_var] = a_val / b_val
        last_var = out_var
    if last_var is None or env[last_var].denominator != 1:
        return []
    return [int(env[last_var])][:cap]


def solve_graph(spec: dict[str, Any], cap: int = 2) -> list[Any]:
    """Independent graph solver: Bellman-Ford + DFS, recursive topo, subset/perm cycles."""
    subtype = str(spec["subtype"])
    nodes = [str(n) for n in spec["nodes"]]
    edges = [(str(u), str(v), int(w)) for u, v, w in spec["edges"]]

    if subtype == "shortest_path":
        start, end = str(spec["start"]), str(spec["end"])
        dist = {u: 10**18 for u in nodes}
        dist[start] = 0
        for _ in range(len(nodes) - 1):
            for u, v, w in edges:
                if dist[u] + w < dist[v]:
                    dist[v] = dist[u] + w
        best = dist[end]
        if best >= 10**17:
            return []
        adj: dict[str, list[tuple[str, int]]] = {u: [] for u in nodes}
        for u, v, w in edges:
            adj[u].append((v, w))
        paths: list[list[str]] = []

        def dfs(u: str, cost: int, path: list[str]) -> None:
            if len(paths) >= cap or cost > best:
                return
            if u == end:
                if cost == best:
                    paths.append(list(path))
                return
            for v, w in adj[u]:
                if v not in path and cost + w <= dist[v]:
                    path.append(v)
                    dfs(v, cost + w, path)
                    path.pop()

        dfs(start, 0, [start])
        return paths

    if subtype == "topo_order":
        adj_t: dict[str, set[str]] = {u: set() for u in nodes}
        for u, v, _ in edges:
            adj_t[u].add(v)
        orders: list[list[str]] = []

        def rec(rem: set[str], cur: list[str]) -> None:
            if len(orders) >= cap:
                return
            if not rem:
                orders.append(list(cur))
                return
            # u is available if no v in rem has edge v -> u
            avail = sorted(u for u in rem if not any(u in adj_t[v] for v in rem))
            for u in avail:
                cur.append(u)
                rec(rem - {u}, cur)
                cur.pop()

        rec(set(nodes), [])
        return orders

    # cycle: DFS from each canonical start node
    adj_c: dict[str, list[str]] = {u: [] for u in nodes}
    for u, v, _ in edges:
        adj_c[u].append(v)
    cycles: list[list[str]] = []
    for s in sorted(nodes):

        def dfs_c(u: str, path: list[str], start_node: str = s) -> None:
            if len(cycles) >= cap:
                return
            for v in sorted(adj_c[u]):
                if v == start_node and len(path) >= 2:
                    cycles.append(list(path))
                    if len(cycles) >= cap:
                        return
                elif v > start_node and v not in path:
                    path.append(v)
                    dfs_c(v, path)
                    path.pop()

        dfs_c(s, [s])
        if len(cycles) >= cap:
            break
    return cycles


def solve_scheduling(spec: dict[str, Any], cap: int = 2) -> list[dict[str, tuple[int, int]]]:
    """Independent scheduling solver using itertools.product over per-meeting domains."""
    meetings = [str(m) for m in spec["meetings"]]
    n_slots = int(spec["n_slots"])
    n_rooms = int(spec["n_rooms"])
    avail = {str(m): [int(s) for s in ss] for m, ss in spec.get("available", {}).items()}
    before = [(str(a), str(b)) for a, b in spec.get("before", [])]
    not_same = [(str(a), str(b)) for a, b in spec.get("not_same_slot", [])]
    room_fixed = {str(m): int(r) for m, r in spec.get("room_fixed", {}).items()}

    domains: list[list[tuple[int, int]]] = []
    for m in meetings:
        slots = avail.get(m, list(range(1, n_slots + 1)))
        rooms = [room_fixed[m]] if m in room_fixed else list(range(1, n_rooms + 1))
        domains.append([(s, r) for s in slots for r in rooms])

    sols: list[dict[str, tuple[int, int]]] = []
    for combo in itertools.product(*domains):
        if len(set(combo)) != len(meetings):
            continue
        assign = dict(zip(meetings, combo, strict=True))
        if any(assign[a][0] >= assign[b][0] for a, b in before):
            continue
        if any(assign[a][0] == assign[b][0] for a, b in not_same):
            continue
        sols.append(assign)
        if len(sols) >= cap:
            break
    return sols


def solve_logic_grid(spec: dict[str, Any], cap: int = 2) -> list[dict[str, list[str]]]:
    """Independent DPLL boolean-cell solver with unit propagation for logic grids."""
    n_pos = int(spec["n_pos"])
    attrs: dict[str, list[str]] = {str(k): [str(v) for v in vs] for k, vs in spec["attrs"].items()}
    clues: list[dict[str, Any]] = list(spec["clues"])

    # Boolean variables: (attr, pos, val) -> True/False
    # Build clauses as list of tuples of ((attr, pos, val), truth_val)
    clauses: list[list[tuple[tuple[str, int, str], bool]]] = []

    for a, vals in attrs.items():
        for p in range(n_pos):
            # At least one val at (a, p)
            clauses.append([((a, p, v), True) for v in vals])
            # At most one val at (a, p)
            for i, v1 in enumerate(vals):
                for v2 in vals[i + 1 :]:
                    clauses.append([((a, p, v1), False), ((a, p, v2), False)])
        for v in vals:
            # At least one pos for (a, v)
            clauses.append([((a, p, v), True) for p in range(n_pos)])
            # At most one pos for (a, v)
            for p1 in range(n_pos):
                for p2 in range(p1 + 1, n_pos):
                    clauses.append([((a, p1, v), False), ((a, p2, v), False)])

    for c in clues:
        kind = c["kind"]
        if kind == "pos_eq":
            clauses.append([((str(c["attr"]), int(c["pos"]), str(c["val"])), True)])
        elif kind == "eq":
            a1, v1, a2, v2 = str(c["a1"]), str(c["v1"]), str(c["a2"]), str(c["v2"])
            for p in range(n_pos):
                clauses.append([((a1, p, v1), False), ((a2, p, v2), True)])
                clauses.append([((a2, p, v2), False), ((a1, p, v1), True)])
        elif kind == "neq":
            a1, v1, a2, v2 = str(c["a1"]), str(c["v1"]), str(c["a2"]), str(c["v2"])
            for p in range(n_pos):
                clauses.append([((a1, p, v1), False), ((a2, p, v2), False)])
        elif kind == "next_to":
            a1, v1, a2, v2 = str(c["a1"]), str(c["v1"]), str(c["a2"]), str(c["v2"])
            for p in range(n_pos):
                nbrs = [((a2, q, v2), True) for q in (p - 1, p + 1) if 0 <= q < n_pos]
                clauses.append([((a1, p, v1), False), *nbrs])
        elif kind == "left_of":
            a1, v1, a2, v2 = str(c["a1"]), str(c["v1"]), str(c["a2"]), str(c["v2"])
            for p in range(n_pos):
                for q in range(p + 1):
                    clauses.append([((a1, p, v1), False), ((a2, q, v2), False)])
        elif kind == "imm_left":
            a1, v1, a2, v2 = str(c["a1"]), str(c["v1"]), str(c["a2"]), str(c["v2"])
            clauses.append([((a1, n_pos - 1, v1), False)])
            clauses.append([((a2, 0, v2), False)])
            for p in range(n_pos - 1):
                clauses.append([((a1, p, v1), False), ((a2, p + 1, v2), True)])

    all_vars = sorted({lit[0] for cl in clauses for lit in cl})
    solutions: list[dict[str, list[str]]] = []

    def dpll(assign: dict[tuple[str, int, str], bool]) -> None:
        if len(solutions) >= cap:
            return
        # Unit propagation
        local = dict(assign)
        changed = True
        while changed:
            changed = False
            for cl in clauses:
                sat = False
                unassigned: list[tuple[tuple[str, int, str], bool]] = []
                for var, pol in cl:
                    if var in local:
                        if local[var] == pol:
                            sat = True
                            break
                    else:
                        unassigned.append((var, pol))
                if sat:
                    continue
                if not unassigned:
                    return
                if len(unassigned) == 1:
                    var, pol = unassigned[0]
                    local[var] = pol
                    changed = True

        if len(local) == len(all_vars):
            grid: dict[str, list[str]] = {}
            for a in sorted(attrs):
                row: list[str] = []
                for p in range(n_pos):
                    val = next(v for v in attrs[a] if local[(a, p, v)])
                    row.append(val)
                grid[a] = row
            solutions.append(grid)
            return

        # Pick a variable from the shortest unsatisfied clause
        best_cl: list[tuple[tuple[str, int, str], bool]] | None = None
        for cl in clauses:
            if any(var in local and local[var] == pol for var, pol in cl):
                continue
            un = [(var, pol) for var, pol in cl if var not in local]
            if best_cl is None or len(un) < len(best_cl):
                best_cl = un
                if len(best_cl) <= 2:
                    break
        pick = best_cl[0][0] if best_cl else next(v for v in all_vars if v not in local)
        for truth in (True, False):
            nxt = dict(local)
            nxt[pick] = truth
            dpll(nxt)
            if len(solutions) >= cap:
                return

    dpll({})
    return solutions


def solve_independent(spec: dict[str, Any], cap: int = 2) -> list[Any]:
    """Dispatch to the independent solver for `spec['family']`."""
    fam = str(spec["family"])
    if fam == "symbolic":
        return solve_symbolic(spec, cap=cap)
    if fam == "arithmetic":
        return solve_arithmetic(spec, cap=cap)
    if fam == "graph":
        return solve_graph(spec, cap=cap)
    if fam == "scheduling":
        return solve_scheduling(spec, cap=cap)
    if fam == "logic_grid":
        return solve_logic_grid(spec, cap=cap)
    raise ValueError(f"unknown family: {fam}")
