"""Analysis metric helpers for s4_reasoning (GAP-01 / GAP-09)."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

_TASK_ID_RE = re.compile(r"^s4v\d+-([a-z_]+)-l(\d+)-(\d+)$")


def facets_from_task_id(task_id: str) -> dict[str, Any]:
    """Parse static facets (family, level, idx) from an S4 task_id."""
    m = _TASK_ID_RE.match(task_id)
    if not m:
        return {}
    return {"family": m.group(1), "level": int(m.group(2)), "idx": int(m.group(3))}


def accuracy_by_level(records: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Compute accuracy and count per difficulty level from Result/output dicts."""
    buckets: dict[int, list[float]] = defaultdict(list)
    for rec in records:
        facets = rec.get("facets") or facets_from_task_id(str(rec.get("task_id", "")))
        lv = facets.get("level")
        if lv is not None:
            buckets[int(lv)].append(float(rec.get("score", 0.0)))
    return {
        lv: {"n": len(scores), "accuracy": sum(scores) / len(scores)}
        for lv, scores in sorted(buckets.items())
    }
