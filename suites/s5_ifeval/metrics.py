"""Analysis metric helpers for s5_ifeval (GAP-01 / GAP-09)."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

_CON_RE = re.compile(r"^s5v\d+-con-k(\d+)-(\d+)$")
_JSON_RE = re.compile(r"^s5v\d+-json-(p|rf)-(\d+)$")
_ADH_RE = re.compile(r"^s5v\d+-adh-(\d+)$")
_PER_RE = re.compile(r"^s5v\d+-per-(\d+)$")


def facets_from_task_id(task_id: str) -> dict[str, Any]:
    """Parse static facets from an S5 task_id."""
    if m := _CON_RE.match(task_id):
        return {"type": "constraints", "k": int(m.group(1)), "idx": int(m.group(2))}
    if m := _JSON_RE.match(task_id):
        return {"type": "json", "variant": m.group(1), "idx": int(m.group(2))}
    if m := _ADH_RE.match(task_id):
        return {"type": "adherence", "idx": int(m.group(1))}
    if m := _PER_RE.match(task_id):
        return {"type": "persistence", "idx": int(m.group(1))}
    return {}


def score_by_constraint_count(records: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Compute mean score per constraint count k."""
    buckets: dict[int, list[float]] = defaultdict(list)
    for rec in records:
        facets = rec.get("facets") or facets_from_task_id(str(rec.get("task_id", "")))
        if facets.get("type") == "constraints" and "k" in facets:
            buckets[int(facets["k"])].append(float(rec.get("score", 0.0)))
    return {
        k: {"n": len(vs), "mean_score": sum(vs) / len(vs)}
        for k, vs in sorted(buckets.items())
    }
