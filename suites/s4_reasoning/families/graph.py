"""S4 family: weighted digraphs (shortest path, topological order, unique cycle)."""

from __future__ import annotations

import heapq
import random
from typing import Any

from s4_reasoning.families._types import Instance

_LEVEL_NODES: dict[int, int] = {1: 5, 2: 7, 3: 9, 4: 11, 5: 13}
_SUBTYPES = ("shortest_path", "topo_order", "cycle")


def _min_paths(
    nodes: list[str], edges: list[tuple[str, str, int]], start: str, end: str, cap: int
) -> tuple[int | None, list[list[str]]]:
    adj: dict[str, list[tuple[str, int]]] = {u: [] for u in nodes}
    for u, v, w in edges:
        adj[u].append((v, w))

    dist: dict[str, int] = {start: 0}
    pq: list[tuple[int, str]] = [(0, start)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, 10**18):
            continue
        for v, w in adj[u]:
            nd = d + w
            if nd < dist.get(v, 10**18):
                dist[v] = nd
                heapq.heappush(pq, (nd, v))

    if end not in dist:
        return None, []
    best = dist[end]

    # Enumerate all paths of total weight == best (positive weights -> DAG of tight edges)
    paths: list[list[str]] = []

    def dfs(u: str, cost: int, path: list[str], seen: set[str]) -> None:
        if len(paths) >= cap:
            return
        if u == end:
            if cost == best:
                paths.append(list(path))
            return
        if cost >= best:
            return
        for v, w in adj[u]:
            if v in seen:
                continue
            if cost + w > best:
                continue
            # Prune if even with remaining tightest bound it can't beat/match best
            if v in dist and cost + w > dist[v]:
                continue
            seen.add(v)
            path.append(v)
            dfs(v, cost + w, path, seen)
            path.pop()
            seen.remove(v)
            if len(paths) >= cap:
                return

    dfs(start, 0, [start], {start})
    return best, paths


def _topo_orders(nodes: list[str], edges: list[tuple[str, str, int]], cap: int) -> list[list[str]]:
    adj: dict[str, list[str]] = {u: [] for u in nodes}
    indeg: dict[str, int] = {u: 0 for u in nodes}
    for u, v, _ in edges:
        if v not in adj[u]:
            adj[u].append(v)
            indeg[v] += 1

    orders: list[list[str]] = []
    cur: list[str] = []

    def backtrack() -> None:
        if len(orders) >= cap:
            return
        if len(cur) == len(nodes):
            orders.append(list(cur))
            return
        avail = sorted(u for u in nodes if indeg[u] == 0 and u not in cur)
        for u in avail:
            cur.append(u)
            for v in adj[u]:
                indeg[v] -= 1
            backtrack()
            for v in adj[u]:
                indeg[v] += 1
            cur.pop()
            if len(orders) >= cap:
                return

    backtrack()
    return orders


def _simple_cycles(
    nodes: list[str], edges: list[tuple[str, str, int]], cap: int
) -> list[list[str]]:
    adj: dict[str, list[str]] = {u: [] for u in nodes}
    for u, v, _ in edges:
        adj[u].append(v)
    for u in nodes:
        adj[u].sort()

    cycles: list[list[str]] = []
    sorted_nodes = sorted(nodes)

    for start in sorted_nodes:
        # Traverse nodes >= start so each simple cycle is discovered once at its min node
        allowed = {u for u in sorted_nodes if u >= start}
        path = [start]
        on_path = {start}

        def dfs(
            u: str,
            start_node: str = start,
            allowed_set: set[str] = allowed,
            path_list: list[str] = path,
            on_set: set[str] = on_path,
        ) -> None:
            if len(cycles) >= cap:
                return
            for v in adj[u]:
                if v == start_node:
                    if len(path_list) >= 2:
                        cycles.append(list(path_list))
                        if len(cycles) >= cap:
                            return
                elif v in allowed_set and v not in on_set:
                    on_set.add(v)
                    path_list.append(v)
                    dfs(v)
                    path_list.pop()
                    on_set.remove(v)
                    if len(cycles) >= cap:
                        return

        dfs(start)
        if len(cycles) >= cap:
            break
    return cycles


def enumerate_solutions(spec: dict[str, Any], cap: int = 2) -> list[Any]:
    """Enumerate complete solutions for the graph subtype, capped at `cap`."""
    subtype = str(spec["subtype"])
    nodes = [str(n) for n in spec["nodes"]]
    edges = [(str(u), str(v), int(w)) for u, v, w in spec["edges"]]
    if subtype == "shortest_path":
        _, paths = _min_paths(nodes, edges, str(spec["start"]), str(spec["end"]), cap)
        return paths
    if subtype == "topo_order":
        return _topo_orders(nodes, edges, cap)
    if subtype == "cycle":
        return _simple_cycles(nodes, edges, cap)
    raise ValueError(f"unknown graph subtype: {subtype}")


def generate(rng: random.Random, level: int, *, subtype_idx: int = 0) -> Instance:
    """Generate a graph instance (shortest_path, topo_order, or cycle) with a unique solution."""
    n_nodes = _LEVEL_NODES[level]
    nodes = [chr(ord("A") + i) for i in range(n_nodes)]
    subtype = _SUBTYPES[subtype_idx % 3]

    for _ in range(200):
        edges: list[tuple[str, str, int]] = []
        seen_edges: set[tuple[str, str]] = set()

        def add_edge(
            u: str,
            v: str,
            w: int,
            seen: set[tuple[str, str]] = seen_edges,
            edge_list: list[tuple[str, str, int]] = edges,
        ) -> None:
            if u != v and (u, v) not in seen:
                seen.add((u, v))
                edge_list.append((u, v, w))

        if subtype == "shortest_path":
            # Build a random DAG-biased weighted graph with a clear start->end path + extra edges
            perm = list(nodes)
            mid = perm[1:-1]
            rng.shuffle(mid)
            order = [perm[0], *mid, perm[-1]]
            for i in range(len(order) - 1):
                add_edge(order[i], order[i + 1], rng.randint(1, 9))
            n_extra = n_nodes + level * 2
            for _ in range(n_extra):
                i, j = sorted(rng.sample(range(n_nodes), 2))
                add_edge(order[i], order[j], rng.randint(1, 15))
                if rng.random() < 0.2:
                    add_edge(order[j], order[i], rng.randint(2, 15))
            spec: dict[str, Any] = {
                "family": "graph",
                "level": level,
                "subtype": subtype,
                "nodes": nodes,
                "edges": [list(e) for e in sorted(edges)],
                "start": order[0],
                "end": order[-1],
            }
            sols = enumerate_solutions(spec, cap=2)
            if len(sols) != 1:
                continue
            dist_val, _ = _min_paths(nodes, edges, order[0], order[-1], 2)
            assert dist_val is not None
            edge_str = ", ".join(f"{u} -> {v} (weight {w})" for u, v, w in sorted(edges))
            prompt_body = (
                f"Weighted Directed Graph — Shortest Path (Level {level}):\n"
                f"Nodes: {', '.join(nodes)}\n"
                f"Directed edges: {edge_str}\n"
                f"Find the minimum total weight of a directed path from {order[0]} to {order[-1]}."
            )
            return Instance(
                prompt_body=prompt_body,
                spec=spec,
                answer=str(dist_val),
                answer_kind="int",
                difficulty_metric=float(n_nodes + len(edges)),
            )

        if subtype == "topo_order":
            order = list(nodes)
            rng.shuffle(order)
            for i in range(n_nodes - 1):
                add_edge(order[i], order[i + 1], 1)
            for _ in range(n_nodes + level):
                i, j = sorted(rng.sample(range(n_nodes), 2))
                add_edge(order[i], order[j], 1)
            spec = {
                "family": "graph",
                "level": level,
                "subtype": subtype,
                "nodes": nodes,
                "edges": [list(e) for e in sorted(edges)],
            }
            sols = enumerate_solutions(spec, cap=2)
            if len(sols) != 1:
                continue
            edge_str = ", ".join(f"{u} -> {v}" for u, v, _ in sorted(edges))
            prompt_body = (
                f"Directed Acyclic Graph — Topological Order (Level {level}):\n"
                f"Nodes: {', '.join(nodes)}\n"
                f"Directed edges: {edge_str}\n"
                "Give the unique valid topological ordering of all nodes as a "
                "comma-separated list."
            )
            return Instance(
                prompt_body=prompt_body,
                spec=spec,
                answer=", ".join(sols[0]),
                answer_kind="list_ordered",
                difficulty_metric=float(n_nodes + len(edges)),
            )

        # subtype == "cycle"
        order = list(nodes)
        rng.shuffle(order)
        # Base forward DAG edges
        for i in range(n_nodes - 1):
            add_edge(order[i], order[i + 1], 1)
        for _ in range(n_nodes):
            i, j = sorted(rng.sample(range(n_nodes), 2))
            add_edge(order[i], order[j], 1)
        # Add exactly one back-edge of span >= 2 to create a unique simple cycle
        span = min(n_nodes - 1, rng.randint(2, max(2, n_nodes // 2 + 1)))
        i0 = rng.randint(0, n_nodes - 1 - span)
        add_edge(order[i0 + span], order[i0], 1)

        spec = {
            "family": "graph",
            "level": level,
            "subtype": subtype,
            "nodes": nodes,
            "edges": [list(e) for e in sorted(edges)],
        }
        sols = enumerate_solutions(spec, cap=2)
        if len(sols) != 1:
            continue
        cyc = sols[0]
        edge_str = ", ".join(f"{u} -> {v}" for u, v, _ in sorted(edges))
        prompt_body = (
            f"Directed Graph — Cycle Detection (Level {level}):\n"
            f"Nodes: {', '.join(nodes)}\n"
            f"Directed edges: {edge_str}\n"
            f"There is a single simple directed cycle in this graph. "
            f"List its nodes in cycle order, starting from the alphabetically first node, "
            f"as a comma-separated list."
        )
        return Instance(
            prompt_body=prompt_body,
            spec=spec,
            answer=", ".join(cyc),
            answer_kind="list_ordered",
            difficulty_metric=float(n_nodes + len(edges)),
        )

    raise RuntimeError(f"graph: failed to generate unique {subtype} instance at level {level}")
