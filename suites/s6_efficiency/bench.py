"""S6 measurement plans, statistics, and summary generation."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any


def plan(
    seed: int,
    repeats: int = 3,
    prompt_lengths: list[int] | None = None,
    gen_lengths: list[int] | None = None,
) -> list[dict[str, Any]]:
    prompts = prompt_lengths or [512, 4096, 16384]
    gens = gen_lengths or [256, 1024]
    result = [{"bucket": "warmup", "target_tokens": 0, "repeat": 0}]
    result.extend(
        {"bucket": "baseline", "target_tokens": 0, "repeat": repeat} for repeat in range(repeats)
    )
    for bucket, targets in (("pp", prompts), ("gen", gens)):
        for target in targets:
            for repeat in range(repeats):
                result.append(
                    {"bucket": f"{bucket}{target}", "target_tokens": target, "repeat": repeat}
                )
    return result


def percentile(values: list[float], fraction: float) -> float:
    values = sorted(values)
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    position = (len(values) - 1) * fraction
    low = math.floor(position)
    high = math.ceil(position)
    return values[low] + (values[high] - values[low]) * (position - low)


def stats(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"n": 0, "median": None, "p25": None, "p75": None, "iqr": None, "cv": None}
    mean = sum(values) / len(values)
    cv = (
        None
        if len(values) < 2 or mean <= 0
        else math.sqrt(sum((x - mean) ** 2 for x in values) / (len(values) - 1)) / mean
    )
    p25 = percentile(values, 0.25)
    p75 = percentile(values, 0.75)
    return {
        "n": len(values),
        "median": percentile(values, 0.5),
        "p25": p25,
        "p75": p75,
        "iqr": p75 - p25,
        "cv": cv,
    }


def summarize(
    rows: list[dict[str, Any]],
    vram: list[dict[str, Any]] | None = None,
    hw_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("meta", {}).get("bucket") == "warmup" or row.get("error"):
            continue
        groups[
            (
                str(row.get("model_id", "")),
                str(row.get("model_label", "")),
                str(row.get("thinking", False)),
                str(row.get("meta", {}).get("bucket", "")),
            )
        ].append(row)
    measurements: list[dict[str, Any]] = []
    for (model_id, label, thinking, bucket), items in groups.items():
        gen = [
            float((x.get("server_stats") or {}).get("tok_per_s", x.get("tok_per_s", 0)))
            for x in items
            if bucket.startswith("gen")
        ]
        pp = [
            float(x.get("meta", {}).get("derived", {}).get("pp_tok_per_s", 0))
            for x in items
            if bucket.startswith("pp")
        ]
        ttft = [float(x.get("ttft_s", 0)) for x in items]
        generation_stats = stats(gen)
        generation_cv = generation_stats["cv"]
        measurements.append(
            {
                "model_id": model_id,
                "model_label": label,
                "thinking": thinking == "True",
                "bucket": bucket,
                "stats": {
                    "gen_tok_per_s": generation_stats,
                    "pp_tok_per_s": stats(pp),
                    "ttft_s": stats(ttft),
                },
                "flags": {
                    "unstable_cv": isinstance(generation_cv, (int, float))
                    and generation_cv >= 0.10,
                    "few_repeats": len(items) < 3,
                    "client_side_timing": not any(x.get("server_stats") for x in items),
                    "cpu_offload": any(
                        x.get("env", {}).get("offload_layers", 0) > 0 for x in items
                    ),
                },
            }
        )
    return {
        "schema": "crucible.s6_summary/1",
        "measurements": measurements,
        "memory": vram or [],
        "hw_profile": hw_profile or {},
        "tokens_per_correct": {},
    }


def summarize_file(
    results: Path, out: Path, vram: Path | None = None, hw_profile: Path | None = None
) -> None:
    rows = [json.loads(line) for line in results.read_text().splitlines() if line.strip()]
    memory = [json.loads(line) for line in vram.read_text().splitlines()] if vram else []
    profile = json.loads(hw_profile.read_text()) if hw_profile else None
    out.write_text(json.dumps(summarize(rows, memory, profile), indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    command = sub.add_parser("summarize")
    command.add_argument("--results", type=Path, required=True)
    command.add_argument("--out", type=Path, required=True)
    command.add_argument("--vram", type=Path)
    command.add_argument("--hw-profile", type=Path)
    args = parser.parse_args()
    if args.command == "summarize":
        summarize_file(args.results, args.out, args.vram, args.hw_profile)
