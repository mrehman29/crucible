"""Analysis metric helpers for s3_longctx (GAP-01 / GAP-09)."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

_TASK_ID_RE = re.compile(r"^s3v\d+-([a-z_]+)-L(\d+)-D(uni|\d+)-(\d+)$")


def facets_from_task_id(task_id: str) -> dict[str, Any]:
    """Parse static facets (type, length, depth, idx) from an S3 task_id."""
    m = _TASK_ID_RE.match(task_id)
    if not m:
        return {}
    d_raw = m.group(3)
    depth: str | int = "uniform" if d_raw == "uni" else int(d_raw)
    return {
        "type": m.group(1),
        "length": int(m.group(2)),
        "depth": depth,
        "idx": int(m.group(4)),
    }


def accuracy_by_length(records: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Compute accuracy per nominal context length."""
    buckets: dict[int, list[float]] = defaultdict(list)
    for rec in records:
        facets = rec.get("facets") or facets_from_task_id(str(rec.get("task_id", "")))
        if "length" in facets:
            buckets[int(facets["length"])].append(float(rec.get("score", 0.0)))
    return {
        ln: {"n": len(vs), "accuracy": sum(vs) / len(vs)}
        for ln, vs in sorted(buckets.items())
    }


def accuracy_by_type(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Compute accuracy per S3 task type."""
    buckets: dict[str, list[float]] = defaultdict(list)
    for rec in records:
        facets = rec.get("facets") or facets_from_task_id(str(rec.get("task_id", "")))
        if "type" in facets:
            buckets[str(facets["type"])].append(float(rec.get("score", 0.0)))
    return {
        t: {"n": len(vs), "accuracy": sum(vs) / len(vs)}
        for t, vs in sorted(buckets.items())
    }


def accuracy_by_depth(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Compute accuracy by depth (10/50/90) plus a separate 'uniform (aggregation)' row.

    Aggregation items have depth='uniform' and are kept in 'uniform (aggregation)'
    rather than mixed into the numeric depth curve.
    """
    numeric: dict[int, list[float]] = defaultdict(list)
    uniform_scores: list[float] = []
    for rec in records:
        facets = rec.get("facets") or facets_from_task_id(str(rec.get("task_id", "")))
        d = facets.get("depth")
        if d is None:
            continue
        score = float(rec.get("score", 0.0))
        if d == "uniform" or facets.get("type") == "aggregation":
            uniform_scores.append(score)
        else:
            numeric[int(d)].append(score)

    out: dict[str, dict[str, Any]] = {
        str(d): {"n": len(vs), "accuracy": sum(vs) / len(vs), "in_depth_curve": True}
        for d, vs in sorted(numeric.items())
    }
    if uniform_scores:
        out["uniform (aggregation)"] = {
            "n": len(uniform_scores),
            "accuracy": sum(uniform_scores) / len(uniform_scores),
            "in_depth_curve": False,
        }
    return out


def depth_curve_points(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return only numeric depth curve points (excludes 'uniform (aggregation)')."""
    by_d = accuracy_by_depth(records)
    return [
        {"depth": int(k), "n": v["n"], "accuracy": v["accuracy"]}
        for k, v in by_d.items()
        if v.get("in_depth_curve") is True
    ]
