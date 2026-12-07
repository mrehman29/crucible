"""Deterministic statistics and hypothesis evaluation for analysis datasets."""

from __future__ import annotations

import random
import re
from collections import Counter, defaultdict
from typing import Any, cast

from crucible.runner import atomic_write_json, atomic_write_text

from .load import Dataset

BOOTSTRAP_RESAMPLES = 10_000
BOOTSTRAP_SEED = 7_421
EXPECT_RE = re.compile(r"^(?P<ratio>ratio)?(?P<op>>=|<=|>|<)(?P<num>[0-9]+(?:\.[0-9]+)?)?$")
ERRORS = ("timeout", "parse_error", "api_error", "context_overflow", "tool_loop_limit")


def bootstrap_ci(values: list[float], *, seed: int = BOOTSTRAP_SEED) -> list[float]:
    """Return a deterministic percentile bootstrap CI for a list of observations."""
    if not values:
        return [None, None]  # type: ignore[list-item]
    if len(values) == 1:
        value = float(values[0])
        return [value, value]
    rng = random.Random(seed)
    n = len(values)
    estimates = [
        sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(BOOTSTRAP_RESAMPLES)
    ]
    estimates.sort()
    return [estimates[int(0.025 * len(estimates))], estimates[int(0.975 * len(estimates)) - 1]]


def parse_expect(value: str) -> tuple[bool, str, float]:
    """Parse coordinator-approved bare, numeric, and ratio expectation syntax."""
    match = EXPECT_RE.fullmatch(value)
    if match is None or (match.group("ratio") and match.group("num") is None):
        raise ValueError("expect must be one of >=, <=, >, <, <op><number>, or ratio<op><number>")
    return bool(match.group("ratio")), match.group("op"), float(match.group("num") or 0.0)


def _passes(value: float, op: str, threshold: float) -> bool:
    return {
        ">=": value >= threshold,
        "<=": value <= threshold,
        ">": value > threshold,
        "<": value < threshold,
    }[op]


def _group_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scores = [float(row["score"]) for row in rows]
    valid_speed = [
        float(row["tok_per_s"])
        for row in rows
        if row.get("error") is None and float(row.get("tok_per_s", 0)) > 0
    ]
    valid_ttft = [
        float(row["ttft_s"])
        for row in rows
        if row.get("error") is None and float(row.get("ttft_s", 0)) > 0
    ]
    errors = Counter(str(row["error"]) for row in rows if row.get("error"))
    return {
        "n": len(rows),
        "mean": sum(scores) / len(scores) if scores else None,
        "score": 100.0 * sum(scores) / len(scores) if scores else None,
        "ci": [100.0 * x for x in bootstrap_ci(scores)] if scores else [None, None],
        "pass_rate": sum(float(row["score"]) == 1.0 for row in rows) / len(rows) if rows else None,
        "seed_sets": sorted({str(row["seed_set"]) for row in rows}),
        "tasks": len({str(row["task_id"]) for row in rows}),
        "errors": dict(sorted(errors.items())),
        "gen_tok_per_s": sum(valid_speed) / len(valid_speed) if valid_speed else None,
        "ttft_s": sum(valid_ttft) / len(valid_ttft) if valid_ttft else None,
    }


def _paired(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> tuple[list[float], dict[str, int]]:
    by_key: dict[tuple[Any, ...], dict[str, dict[str, Any]]] = defaultdict(dict)
    for row, label in [(row, "a") for row in a] + [(row, "b") for row in b]:
        key = (row["suite"], row["task_id"], row["thinking"], row["seed_set"])
        by_key[key][label] = row
    diffs: list[float] = []
    discordant = {"a_pass_b_fail": 0, "a_fail_b_pass": 0}
    for pair in by_key.values():
        if set(pair) != {"a", "b"}:
            continue
        diffs.append(float(pair["a"]["score"]) - float(pair["b"]["score"]))
        a_pass = float(pair["a"]["score"]) == 1.0
        b_pass = float(pair["b"]["score"]) == 1.0
        if a_pass and not b_pass:
            discordant["a_pass_b_fail"] += 1
        if b_pass and not a_pass:
            discordant["a_fail_b_pass"] += 1
    return diffs, discordant


def _holm(p_values: list[float]) -> list[float]:
    order = sorted(range(len(p_values)), key=lambda index: (p_values[index], index))
    adjusted = [0.0] * len(p_values)
    previous = 0.0
    for rank, index in enumerate(order):
        value = min(1.0, (len(p_values) - rank) * p_values[index])
        previous = max(previous, value)
        adjusted[index] = previous
    return adjusted


def _efficiency(rows: list[dict[str, Any]]) -> dict[str, Any]:
    speed = [row for row in rows if row.get("error") is None and float(row.get("tok_per_s", 0)) > 0]
    ttft = [row for row in rows if row.get("error") is None and float(row.get("ttft_s", 0)) > 0]
    vram = [
        row.get("server_stats", {}).get("peak_vram_gb")
        for row in rows
        if isinstance(row.get("server_stats"), dict)
    ]
    offload = [
        row.get("server_stats", {}).get("offload_layers")
        for row in rows
        if isinstance(row.get("server_stats"), dict)
    ]
    graded = [
        row for row in rows if row.get("suite") != "s6_efficiency" and row.get("error") is None
    ]
    correct = [row for row in graded if float(row["score"]) == 1.0]
    token_total = sum(
        int(row.get("completion_tokens", 0)) + int(row.get("reasoning_tokens", 0)) for row in graded
    )
    return {
        "gen_tok_per_s": sum(float(row["tok_per_s"]) for row in speed) / len(speed)
        if speed
        else None,
        "ttft_s": sum(float(row["ttft_s"]) for row in ttft) / len(ttft) if ttft else None,
        "peak_vram_gb": sum(float(x) for x in vram if isinstance(x, (int, float)))
        / len([x for x in vram if isinstance(x, (int, float))])
        if any(isinstance(x, (int, float)) for x in vram)
        else None,
        "offload_layers": sum(float(x) for x in offload if isinstance(x, (int, float)))
        / len([x for x in offload if isinstance(x, (int, float))])
        if any(isinstance(x, (int, float)) for x in offload)
        else None,
        "tokens_per_correct": token_total / len(correct) if correct else None,
        "excluded_speed_records": len(rows) - len(speed),
    }


def _fairness(dataset: Dataset, label_a: str, label_b: str) -> dict[str, Any]:
    """Check the configured environment identity before speed comparisons."""
    rows_a = [row for row in dataset.records if row["model_label"] == label_a]
    rows_b = [row for row in dataset.records if row["model_label"] == label_b]
    if not dataset.study.fairness.same_engine_required:
        return {"comparable": True, "reason": "same_engine_required is disabled"}
    fields = ("engine", "engine_version", "backend_version")
    identities = [
        {field: row.get("env", {}).get(field) for field in fields} for row in rows_a + rows_b
    ]
    if not identities or any(
        any(value is None for value in identity.values()) for identity in identities
    ):
        return {
            "comparable": False,
            "reason": "missing engine, engine_version, or backend_version identity",
        }
    if len({tuple(identity.values()) for identity in identities}) != 1:
        return {"comparable": False, "reason": "engine, engine_version, or backend_version differs"}
    return {"comparable": True, "reason": "environment identity matches"}


def _hypotheses(dataset: Dataset, models: dict[str, Any]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for hypothesis in dataset.study.hypotheses:
        if hypothesis.check is None:
            output.append(
                {
                    "id": hypothesis.id,
                    "text": hypothesis.text,
                    "verdict": "text_only",
                    "reason": "manual hypothesis",
                }
            )
            continue
        check = hypothesis.check
        try:
            ratio, op, threshold = parse_expect(check.expect)
        except ValueError as exc:
            raise ValueError(f"hypothesis {hypothesis.id}: {exc}") from exc
        a, b = check.compare
        values = [
            models.get(a, {}).get("metrics", {}).get(check.metric),
            models.get(b, {}).get("metrics", {}).get(check.metric),
        ]
        if values[0] is None or values[1] is None or (ratio and values[1] <= 0):
            verdict = "inconclusive"
            reason = "insufficient data or non-positive ratio denominator"
            observed = None
        else:
            observed = values[0] / values[1] if ratio else values[0] - values[1]
            verdict = "supported" if _passes(observed, op, threshold) else "rejected"
            reason = "threshold comparison"
        output.append(
            {
                "id": hypothesis.id,
                "text": hypothesis.text,
                "metric": check.metric,
                "compare": [a, b],
                "expect": check.expect,
                "observed": observed,
                "threshold": threshold,
                "verdict": verdict,
                "reason": reason,
            }
        )
    return output


def analyze_dataset(dataset: Dataset) -> dict[str, Any]:
    """Compute and persist the complete deterministic summary and Markdown artifacts."""
    records = list(dataset.records)
    groups: dict[tuple[str, bool, str], list[dict[str, Any]]] = defaultdict(list)
    for row in records:
        groups[(str(row["model_label"]), bool(row["thinking"]), str(row["suite"]))].append(row)
    suite_stats = {
        "|".join([label, str(mode), suite]): _group_stats(rows)
        for (label, mode, suite), rows in sorted(groups.items())
    }
    model_rows: list[dict[str, Any]] = []
    models: dict[str, Any] = {}
    quality_suites = [suite for suite in dataset.study.suites if suite != "s6_efficiency"]
    for label, metadata in sorted(dataset.models.items()):
        rows = [
            row for row in records if row["model_label"] == label and row["suite"] in quality_suites
        ]
        aggregate = _group_stats(rows)
        suite_values = {
            suite: _group_stats(
                [row for row in records if row["model_label"] == label and row["suite"] == suite]
            )["score"]
            for suite in quality_suites
        }
        if dataset.study.score_weights == "default":
            weights = {suite: 1.0 for suite in quality_suites}
        else:
            weights = {str(key): float(value) for key, value in dataset.study.score_weights.items()}
        available = [
            (float(cast(float, suite_values[suite])), weights.get(suite, 0.0))
            for suite in quality_suites
            if suite_values.get(suite) is not None and weights.get(suite, 0.0) > 0
        ]
        score = (
            sum(value * weight for value, weight in available)
            / sum(weight for _, weight in available)
            if available
            else None
        )
        metrics = {
            "crucible_score": score,
            "gen_tok_per_s": _efficiency([row for row in records if row["model_label"] == label])[
                "gen_tok_per_s"
            ],
        }
        info = {
            "model_id": metadata["id"],
            "display_name": metadata["display_name"],
            "tags": metadata["tags"],
            "n_tasks": aggregate["n"],
            "crucible_score": score,
            "pass_rate": aggregate["pass_rate"],
            "mean_tok_per_s": metrics["gen_tok_per_s"],
            "metrics": metrics,
        }
        models[label] = info
        model_rows.append(
            {
                "label": label,
                "score": score,
                "ci": aggregate["ci"],
                "n": aggregate["n"],
                "pass_rate": aggregate["pass_rate"],
                "efficiency": _efficiency([row for row in records if row["model_label"] == label]),
            }
        )
    comparisons: list[dict[str, Any]] = []
    raw_ps: list[float] = []
    for comparison in dataset.study.comparisons:
        diffs, discordant = _paired(
            [row for row in records if row["model_label"] == comparison.a],
            [row for row in records if row["model_label"] == comparison.b],
        )
        ci = bootstrap_ci(diffs)
        p = (
            1.0
            if not diffs
            else min(
                1.0,
                2
                * min(
                    sum(x <= 0 for x in diffs) / len(diffs), sum(x >= 0 for x in diffs) / len(diffs)
                ),
            )
        )
        raw_ps.append(p)
        comparisons.append(
            {
                "id": comparison.id,
                "a": comparison.a,
                "b": comparison.b,
                "question": comparison.question,
                "diff": sum(diffs) / len(diffs) if diffs else None,
                "ci": ci,
                "p": p,
                "discordant": discordant,
                "n": len(diffs),
                "verdict": "inconclusive" if not diffs or (ci[0] <= 0 <= ci[1]) else "supported",
                "fairness": _fairness(dataset, comparison.a, comparison.b),
            }
        )
    for comp_record, p_holm in zip(comparisons, _holm(raw_ps), strict=True):
        comp_record["p_holm"] = p_holm
    errors = dict(sorted(Counter(str(row["error"]) for row in records if row.get("error")).items()))
    thinking_effect: dict[str, Any] = {}
    for label in sorted(dataset.models):
        on = [row for row in records if row["model_label"] == label and row["thinking"]]
        off = [row for row in records if row["model_label"] == label and not row["thinking"]]
        on_by_key = {(row["suite"], row["task_id"], row["seed_set"]): row for row in on}
        off_by_key = {(row["suite"], row["task_id"], row["seed_set"]): row for row in off}
        keys = sorted(set(on_by_key) & set(off_by_key))
        deltas = [float(on_by_key[key]["score"]) - float(off_by_key[key]["score"]) for key in keys]
        thinking_effect[label] = {
            "score_delta": sum(deltas) / len(deltas) if deltas else None,
            "n": len(deltas),
        }
    efficiency = {
        label: _efficiency([row for row in records if row["model_label"] == label])
        for label in sorted(dataset.models)
    }
    summary: dict[str, Any] = {
        "study": dataset.study_name,
        "title": dataset.study.title,
        "run_id": dataset.run_id,
        "stub": False,
        "total_results": len(records),
        "models": models,
        "leaderboard": model_rows,
        "modes": sorted({bool(row["thinking"]) for row in records}),
        "suite_stats": suite_stats,
        "comparisons": comparisons,
        "hypotheses": [],
        "thinking_effect": thinking_effect,
        "errors": errors,
        "efficiency": efficiency,
        "charts": [],
        "source_files": list(dataset.source_files),
        "warnings": list(dataset.warnings),
        "surprises": "Insufficient data for deterministic surprise selection.",
    }
    summary["hypotheses"] = _hypotheses(dataset, models)
    directory = dataset.analysis_dir
    directory.mkdir(parents=True, exist_ok=True)
    atomic_write_json(directory / "summary.json", summary)
    atomic_write_text(directory / "leaderboard.md", _leaderboard_markdown(summary))
    atomic_write_text(directory / "hypotheses.md", _hypotheses_markdown(summary))
    atomic_write_text(
        directory / "surprises.md",
        "# Surprises\n\nInsufficient data for deterministic surprise selection.\n",
    )
    from .charts import render_all

    summary["charts"] = render_all(
        study=dataset.study_name, results_dir=dataset.analysis_dir.parent.parent
    )
    atomic_write_json(directory / "summary.json", summary)
    return summary


def _leaderboard_markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# Leaderboard",
        "",
        "| Label | Score | 95% CI | Tasks | Pass rate | tok/s |",
        "|---|---:|---|---:|---:|---:|",
    ]
    for row in summary["leaderboard"]:
        efficiency = row["efficiency"]["gen_tok_per_s"]
        lines.append(
            f"| {row['label']} | {row['score']} | {row['ci'][0]}–{row['ci'][1]} | "
            f"{row['n']} | {row['pass_rate']} | {efficiency} |"
        )
    return "\n".join(lines) + "\n"


def _hypotheses_markdown(summary: dict[str, Any]) -> str:
    return "# Hypotheses\n\n" + "\n".join(
        f"## {row['id']}: {row['text']}\n\n**Verdict:** {row['verdict']}\n\n"
        f"{row.get('reason', '')}\n"
        for row in summary["hypotheses"]
    )


__all__ = ["analyze_dataset", "bootstrap_ci", "parse_expect"]
