"""Token cost per correct answer."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def compute(rows: list[dict[str, Any]]) -> dict[tuple[str, bool, str], dict[str, Any]]:
    grouped: dict[tuple[str, bool, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("suite") != "s6_efficiency":
            grouped[
                (
                    str(row.get("model_id", "")),
                    bool(row.get("thinking", False)),
                    str(row.get("suite", "")),
                )
            ].append(row)
    result: dict[tuple[str, bool, str], dict[str, Any]] = {}
    for key, values in grouped.items():
        correct = sum(bool(row.get("passed", False)) for row in values)
        completion = sum(int(row.get("completion_tokens", 0)) for row in values)
        reasoning = sum(int(row.get("reasoning_tokens", 0)) for row in values)
        result[key] = {
            "tasks": len(values),
            "correct": correct,
            "completion_tokens": completion,
            "reasoning_tokens": reasoning,
            "completion_tokens_per_correct": completion / correct if correct else None,
            "reasoning_tokens_per_correct": reasoning / correct if correct else None,
            "errors": sum(row.get("error") is not None for row in values),
            "reason": None if correct else "no correct answers",
        }
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    value = compute(
        [json.loads(line) for line in args.results.read_text().splitlines() if line.strip()]
    )
    text = json.dumps(
        {"|".join(map(str, key)): item for key, item in value.items()}, indent=2, sort_keys=True
    )
    if args.out:
        args.out.write_text(text + "\n")
    else:
        print(text)
