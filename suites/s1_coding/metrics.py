"""Pure S1 result metrics."""

from __future__ import annotations

from collections import defaultdict
from typing import Any


def pass_at_1(rows: list[dict[str, Any]]) -> dict[tuple[str, bool], dict[str, Any]]:
    grouped: dict[tuple[str, bool], dict[Any, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if row.get("suite") == "s1_coding":
            grouped[(str(row.get("model_id", "")), bool(row.get("thinking", False)))][
                row.get("seed")
            ].append(float(row.get("score", 0.0)))
    return {
        key: {
            "per_seed": {seed: sum(values) / len(values) for seed, values in seeds.items()},
            "mean": sum(sum(v) / len(v) for v in seeds.values()) / len(seeds) if seeds else 0.0,
            "n_seeds": len(seeds),
        }
        for key, seeds in grouped.items()
    }


def by_category(rows: list[dict[str, Any]]) -> dict[str, float]:
    groups: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        if row.get("suite") == "s1_coding":
            groups[str(row.get("meta", {}).get("bucket", row.get("bucket", "")))].append(
                float(row.get("score", 0))
            )
    return {key: sum(values) / len(values) for key, values in groups.items() if values}
