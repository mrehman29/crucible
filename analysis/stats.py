"""Deterministic statistics and hypothesis evaluation for analysis datasets."""

from __future__ import annotations

import math
import random
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from fractions import Fraction
from typing import Any, cast

from crucible.metrics import (
    SUPPORTED_HYPOTHESIS_METRICS,
    is_supported_hypothesis_metric,
    unsupported_metric_message,
)

from ._io import (
    atomic_write_json,
    atomic_write_text,
    preflight_artifact_destinations,
    strict_json_text,
)
from .load import AnalysisError, Dataset

BOOTSTRAP_RESAMPLES = 10_000
BOOTSTRAP_SEED = 7_421
MIN_DECODE_WINDOW_S = 0.05
EXPECT_RE = re.compile(r"^(?P<ratio>ratio)?(?P<op>>=|<=|>|<)(?P<num>[0-9]+(?:\.[0-9]+)?)?$")
ERRORS = ("timeout", "parse_error", "api_error", "context_overflow", "tool_loop_limit")


NO_CI_FEW_CLUSTERS = "no confidence interval (fewer than two task clusters)"
NO_CI_NO_SUITE_VARIES = (
    "no confidence interval (no contributing suite has two or more task clusters to resample)"
)


def _no_ci_undefined_draws(undefined: int, *, nonfinite: bool = False) -> str:
    return (
        "no confidence interval: an aggregate was not representable in "
        if nonfinite
        else "no confidence interval: the ratio denominator was not positive in "
    ) + f"{undefined} of {BOOTSTRAP_RESAMPLES} bootstrap draws"


def _finite_float(value: Any) -> float | None:
    """``value`` as a finite float, or None (missing, non-numeric, NaN or infinite)."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        # OverflowError: an integer too large for a float (for example 10**400).
        return None
    return number if math.isfinite(number) else None


def _finite_mean(values: list[float]) -> float | None:
    """Keep the historical expression; recover only overflowing finite sums."""
    if not values or any(_finite_float(value) is None for value in values):
        return None
    try:
        ordinary = sum(values) / len(values)
    except OverflowError:
        ordinary = math.inf
    if math.isfinite(ordinary):
        return ordinary
    return _finite_float(sum((Fraction(value) for value in values), Fraction()) / len(values))


def _finite_ratio(numerators: list[float], denominators: list[float]) -> float | None:
    """Never divide by an overflowed intermediate denominator."""
    if not numerators or not denominators:
        return None
    if any(_finite_float(value) is None for value in numerators + denominators):
        return None
    numerator, denominator = sum(numerators), sum(denominators)
    if math.isfinite(numerator) and math.isfinite(denominator):
        return _finite_float(numerator / denominator) if denominator > 0 else None
    exact_denominator = sum((Fraction(value) for value in denominators), Fraction())
    if exact_denominator <= 0:
        return None
    return _finite_float(
        sum((Fraction(value) for value in numerators), Fraction()) / exact_denominator
    )


def _ratio_failure(numerators: list[float], denominators: list[float]) -> str:
    """A precise cause, evaluated only after a ratio is unavailable."""
    if any(_finite_float(value) is None for value in numerators + denominators):
        return "aggregate not representable"
    if sum((Fraction(value) for value in denominators), Fraction()) <= 0:
        return "ratio denominator nonpositive"
    return "aggregate not representable"


def _finite_divide(numerator: int | float, denominator: int | float) -> float | None:
    try:
        return _finite_float(numerator / denominator) if denominator > 0 else None
    except OverflowError:
        return _finite_float(Fraction(numerator) / Fraction(denominator))


def _finite_weighted_mean(values: list[tuple[float, float]]) -> float | None:
    """Preserve ordinary product/sum order, recovering finite weighted results."""
    if not values or any(
        _finite_float(value) is None or _finite_float(weight) is None for value, weight in values
    ):
        return None
    numerator = sum(value * weight for value, weight in values)
    denominator = sum(weight for _, weight in values)
    if math.isfinite(numerator) and math.isfinite(denominator):
        return _finite_divide(numerator, denominator)
    exact_denominator = sum((Fraction(weight) for _, weight in values), Fraction())
    if exact_denominator <= 0:
        return None
    return _finite_float(
        sum((Fraction(value) * Fraction(weight) for value, weight in values), Fraction())
        / exact_denominator
    )


def _valid_ttft(row: dict[str, Any]) -> float | None:
    """The row's time to first token when it can enter a TTFT mean: no error, finite and
    positive. A non-finite value (``Infinity`` or an integer too large for a float in the
    raw record) is excluded, so a mean is never infinite and summary.json stays strict JSON."""
    if row.get("error") is not None:
        return None
    ttft = _finite_float(row.get("ttft_s", 0))
    return ttft if ttft is not None and ttft > 0 else None


def _is_valid_speed_row(row: dict[str, Any]) -> bool:
    """Exclude errored rows, missing, non-finite (NaN, inf) or non-positive throughput, and
    measured decode windows (``latency_s - ttft_s``) under 50 ms, zero-length included, so one
    bad record cannot poison a speed mean. Legacy records without timing stay eligible."""
    if row.get("error") is not None:
        return False
    tok = _finite_float(row.get("tok_per_s"))
    if tok is None or tok <= 0:
        return False
    lat = _finite_float(row.get("latency_s", 0))
    ttft = _finite_float(row.get("ttft_s", 0))
    if lat is None or ttft is None:
        return False
    recorded = row.get("timing_recorded")
    if recorded is None:
        # Rows not built by the loader: timing counts as present when either value is set.
        recorded = lat > 0 or ttft > 0
    if not recorded:
        # Legacy record without timing fields: no decode window to check.
        return True
    # Measured timing, zero included: the decode window must be at least 50 ms. A zero or
    # near-zero window gives an inflated throughput (the client divides by max(window, 1e-6)).
    # Timings are recorded to six decimal places, so compare whole microseconds: a recorded
    # 0.150000 - 0.100000 window is exactly 50 ms, although the float difference is
    # 0.04999999999999999.
    lat_us, ttft_us = lat * 1_000_000, ttft * 1_000_000
    if not (math.isfinite(lat_us) and math.isfinite(ttft_us)):
        # A finite timing that overflows when scaled (for example 1e308 s) is not a
        # measurement: exclude the row instead of letting round(inf) abort the analysis.
        return False
    window_us = round(lat_us) - round(ttft_us)
    return window_us >= round(MIN_DECODE_WINDOW_S * 1_000_000)


def bootstrap_ci(
    values: list[float],
    *,
    task_ids: list[str] | None = None,
    seed: int = BOOTSTRAP_SEED,
    reasons: list[str] | None = None,
) -> list[float]:
    """Return a deterministic percentile bootstrap CI clustered by task.

    Each replicate resamples whole task clusters and reports the mean over the resampled
    pairs (sum of their values divided by their number), the same pair-weighted mean the
    callers report as the point estimate, so tasks with more repeats weigh the same in both.

    Fewer than two independent task clusters (one value, or repeats of a single task) give
    no interval: every replicate would repeat the same cluster. The result is then
    ``[None, None]``; callers keep their point estimate and counts.
    """
    if not values:
        return [None, None]  # type: ignore[list-item]
    rng = random.Random(seed)
    if task_ids is not None and len(task_ids) != len(values):
        raise ValueError("task_ids must have the same length as values")
    strata: list[list[float]] = []
    if task_ids is None:
        strata = [[value] for value in values]
    else:
        grouped: dict[str, list[float]] = defaultdict(list)
        for task_id, value in zip(task_ids, values, strict=True):
            grouped[str(task_id)].append(value)
        strata = [grouped[key] for key in sorted(grouped)]
    if len(strata) < 2:
        return [None, None]  # type: ignore[list-item]
    n = len(strata)
    estimates = []
    undefined = 0
    for _ in range(BOOTSTRAP_RESAMPLES):
        sampled = [strata[rng.randrange(n)] for _ in range(n)]
        ordinary = sum(sum(group) for group in sampled) / sum(len(group) for group in sampled)
        estimate = (
            ordinary
            if math.isfinite(ordinary)
            else _finite_mean([value for group in sampled for value in group])
        )
        if estimate is None or not math.isfinite(estimate):
            undefined += 1
            continue
        estimates.append(estimate)
    if undefined:
        if reasons is not None:
            reasons.append(_no_ci_undefined_draws(undefined, nonfinite=True))
        return [None, None]  # type: ignore[list-item]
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
    valid_speed = [float(row["tok_per_s"]) for row in rows if _is_valid_speed_row(row)]
    valid_ttft = [ttft for row in rows if (ttft := _valid_ttft(row)) is not None]
    errors = Counter(str(row["error"]) for row in rows if row.get("error"))
    return {
        "n": len(rows),
        "mean": sum(scores) / len(scores) if scores else None,
        "score": 100.0 * sum(scores) / len(scores) if scores else None,
        "ci": [
            None if x is None else 100.0 * x
            for x in bootstrap_ci(scores, task_ids=[str(row["task_id"]) for row in rows])
        ]
        if scores
        else [None, None],
        "pass_rate": sum(float(row["score"]) == 1.0 for row in rows) / len(rows) if rows else None,
        "seed_sets": sorted({str(row["seed_set"]) for row in rows}),
        "tasks": len({str(row["task_id"]) for row in rows}),
        "errors": dict(sorted(errors.items())),
        "gen_tok_per_s": _finite_mean(valid_speed),
        "ttft_s": _finite_mean(valid_ttft),
    }


def _paired(
    a: list[dict[str, Any]], b: list[dict[str, Any]]
) -> tuple[list[float], dict[str, int], list[str]]:
    diffs, discordant, task_ids, _ = _paired_with_clusters(a, b)
    return diffs, discordant, task_ids


def _paired_with_clusters(
    a: list[dict[str, Any]], b: list[dict[str, Any]]
) -> tuple[list[float], dict[str, int], list[str], dict[str, int]]:
    """Matched pairs: score differences, pair-level discordant counts, task ids in diff
    order, and each suite-task cluster's net discordance (A-pass/B-fail pairs minus
    A-fail/B-pass pairs), the unit of the cluster-aware significance test."""
    by_key: dict[tuple[Any, ...], dict[str, dict[str, Any]]] = defaultdict(dict)
    for row, label in [(row, "a") for row in a] + [(row, "b") for row in b]:
        key = (
            row["suite"],
            row["task_id"],
            row["thinking"],
            row["seed_set"],
            row.get("pairing_seed"),
        )
        if label in by_key[key]:
            raise AnalysisError(f"duplicate pairing key: {key!r}")
        by_key[key][label] = row
    diffs: list[float] = []
    task_ids: list[str] = []
    discordant = {"a_pass_b_fail": 0, "a_fail_b_pass": 0}
    cluster_net: dict[str, int] = defaultdict(int)
    for pair in by_key.values():
        if set(pair) != {"a", "b"}:
            continue
        diffs.append(float(pair["a"]["score"]) - float(pair["b"]["score"]))
        task_ids.append(str(pair["a"]["task_id"]))
        cluster = _cluster_id(pair["a"]["suite"], pair["a"]["task_id"])
        a_pass = float(pair["a"]["score"]) == 1.0
        b_pass = float(pair["b"]["score"]) == 1.0
        if a_pass and not b_pass:
            discordant["a_pass_b_fail"] += 1
            cluster_net[cluster] += 1
        if b_pass and not a_pass:
            discordant["a_fail_b_pass"] += 1
            cluster_net[cluster] -= 1
    return diffs, discordant, task_ids, dict(cluster_net)


DIRECTION_CONFLICT_REASON = (
    "direction withheld: the mean-score difference and the exact-pass net discordance "
    "favor different models (or the net discordance is zero)"
)


def _directional_verdict(diff: float, binary_net: int) -> tuple[str, str | None]:
    """Combined direction for a row that passed the CI and Holm gates.

    The CI describes the mean (partial-credit) score difference; the p-value tests net
    exact-pass discordance. A winner is named only when both point to the same model
    (``diff * binary_net > 0``); otherwise the direction is withheld with a reason.
    """
    if diff * binary_net > 0:
        return ("a_higher" if diff > 0 else "b_higher"), None
    return "no_significant_difference", DIRECTION_CONFLICT_REASON


def _cluster_mcnemar_p(cluster_net: dict[str, int]) -> float:
    """Exact two-sided task-cluster sign-flip test of net binary discordance.

    Repeats of one task (seeds, thinking modes) are not independent trials, so the
    randomization unit is the suite-task cluster, as in the bootstrap. Each cluster
    contributes its net discordance d = (A-pass/B-fail pairs) - (A-fail/B-pass pairs), so
    the statistic sum(d) is the pair-weighted binary contrast. Null hypothesis: task
    clusters are independent and, within each task, the whole outcome vector (all its
    seeds and modes) is exchangeable between A and B. Under it every cluster's d is as
    likely to be -d, and sum(d) is referred to its exact distribution over the 2^k sign
    flips of the k clusters with d != 0, counted by integer convolution (deterministic, no
    sampling; at most about k * sum|d| states). The p-value is the share of flips with
    |sum| at least the observed |sum|, ties included. With one pair per task this is
    exactly the exact two-sided McNemar test. Equal marginal pass rates alone do not imply
    this null. Replicating the whole design uniformly (every task's outcomes repeated the
    same number of times) scales every d alike and leaves p unchanged; repeating only some
    tasks re-weights them and can change p, as the pair-weighted contrast intends.
    """
    nets = [abs(value) for value in cluster_net.values() if value]
    if not nets:
        return 1.0
    observed = abs(sum(value for value in cluster_net.values()))
    counts: dict[int, int] = {0: 1}
    for net in nets:
        shifted: dict[int, int] = defaultdict(int)
        for total, ways in counts.items():
            shifted[total + net] += ways
            shifted[total - net] += ways
        counts = shifted
    extreme = sum(ways for total, ways in counts.items() if abs(total) >= observed)
    return float(min(1.0, extreme / 2 ** len(nets)))


def _surprises(records: list[dict[str, Any]]) -> str:
    public_records = [
        row for row in records if row.get("seed_set") != "private" and row.get("output_ref")
    ]
    non_error_failures = sorted(
        [
            row
            for row in public_records
            if not row.get("error") and float(row.get("score", 0)) < 1.0
        ],
        key=lambda row: (
            float(row.get("score", 0)),
            str(row.get("suite", "")),
            str(row.get("task_id", "")),
            str(row.get("model_label", "")),
        ),
    )
    errored = sorted(
        [row for row in public_records if row.get("error")],
        key=lambda row: (
            str(row.get("suite", "")),
            str(row.get("task_id", "")),
            str(row.get("model_label", "")),
        ),
    )
    successes = sorted(
        [
            row
            for row in public_records
            if not row.get("error") and float(row.get("score", 0)) >= 1.0
        ],
        key=lambda row: (
            str(row.get("suite", "")),
            str(row.get("task_id", "")),
            str(row.get("model_label", "")),
        ),
    )

    def _round_robin_by_model(pool: list[dict[str, Any]]) -> list[dict[str, Any]]:
        buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in pool:
            buckets[str(item.get("model_label", ""))].append(item)
        ordered_labels = sorted(buckets)
        interleaved: list[dict[str, Any]] = []
        idx = 0
        while True:
            added = False
            for lbl in ordered_labels:
                if idx < len(buckets[lbl]):
                    interleaved.append(buckets[lbl][idx])
                    added = True
            if not added:
                break
            idx += 1
        return interleaved

    eligible = (
        _round_robin_by_model(non_error_failures)
        + _round_robin_by_model(errored)
        + _round_robin_by_model(successes)
    )[:10]
    if len(eligible) < 5:
        return "Insufficient data for deterministic surprise selection."
    return "\n".join(
        f"- {row['model_label']} / {row['task_id']}: score={row['score']}; "
        f"error={row.get('error') or 'none'}; output={row['output_ref']}"
        for row in eligible
    )


def _holm(p_values: list[float]) -> list[float]:
    order = sorted(range(len(p_values)), key=lambda index: (p_values[index], index))
    adjusted = [0.0] * len(p_values)
    previous = 0.0
    for rank, index in enumerate(order):
        value = min(1.0, (len(p_values) - rank) * p_values[index])
        previous = max(previous, value)
        adjusted[index] = previous
    return adjusted


def _score_weights(dataset: Dataset) -> dict[str, float]:
    suites = [suite for suite in dataset.study.suites if suite != "s6_efficiency"]
    if dataset.study.score_weights == "default":
        return {suite: 1.0 for suite in suites}
    return {
        str(key): float(value)
        for key, value in dataset.study.score_weights.items()
        if str(key) != "s6_efficiency"
    }


def _positive_score_suites(dataset: Dataset) -> set[str]:
    """Suites that contribute to the weighted Crucible Score (weight above zero)."""
    return {suite for suite, weight in _score_weights(dataset).items() if weight > 0}


def _suite_bootstrap_varies(tasks_per_suite: list[int]) -> bool:
    """A suite-stratified bootstrap varies only if some suite has two or more task clusters."""
    return any(count >= 2 for count in tasks_per_suite)


def _integer_length(value: Any) -> int | None:
    """A context length as an int: integers, integral floats and integer strings only.

    Fractional values (``4096.5``) and booleans are rejected instead of truncated by int().
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if math.isfinite(value) and value.is_integer() else None
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _cluster_id(suite: Any, task_id: Any) -> str:
    """Bootstrap cluster key: suite and task together (task ids may repeat across suites)."""
    return f"{suite}\x00{task_id}"


def _speed_rows(rows: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> list[dict[str, Any]]:
    """The rows that contribute to speed means (the same rule as ``_efficiency``)."""
    return [row for row in rows if _is_valid_speed_row(row)]


def _task_clusters(pairs: list[tuple[dict[str, Any], dict[str, Any]]]) -> int:
    """Number of distinct suite-task clusters behind a set of matched pairs."""
    return len({(str(pair[0]["suite"]), str(pair[0]["task_id"])) for pair in pairs})


def _weighted_score(rows: list[dict[str, Any]], dataset: Dataset) -> float | None:
    weights = _score_weights(dataset)
    values: list[tuple[float, float]] = []
    for suite in weights:
        suite_rows = [row for row in rows if row.get("suite") == suite]
        if suite_rows and weights[suite] > 0:
            values.append(
                (
                    100.0 * sum(float(row["score"]) for row in suite_rows) / len(suite_rows),
                    weights[suite],
                )
            )
    if not values:
        return None
    return _finite_weighted_mean(values)


def _weighted_score_totals(totals: dict[str, tuple[float, int]], dataset: Dataset) -> float | None:
    weights = _score_weights(dataset)
    values = [
        (100.0 * total / count, weights[suite])
        for suite, (total, count) in totals.items()
        if suite in weights and count and weights[suite] > 0
    ]
    return _finite_weighted_mean(values) if values else None


def _weighted_score_ci(rows: list[dict[str, Any]], dataset: Dataset) -> list[float | None]:
    weights = _score_weights(dataset)
    by_suite_task: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        suite = str(row.get("suite", ""))
        if suite in weights and weights[suite] > 0:
            by_suite_task[suite][str(row["task_id"])].append(float(row["score"]))
    if not by_suite_task:
        return [None, None]
    if not _suite_bootstrap_varies([len(tasks) for tasks in by_suite_task.values()]):
        # Each suite resamples only within itself: one task per suite gives no interval.
        return [None, None]
    task_summaries: dict[str, list[tuple[float, int]]] = {
        suite: [(sum(scores), len(scores)) for _, scores in sorted(tasks.items())]
        for suite, tasks in sorted(by_suite_task.items())
    }
    rng = random.Random(BOOTSTRAP_SEED)
    estimates: list[float] = []
    for _ in range(BOOTSTRAP_RESAMPLES):
        sampled_totals: dict[str, tuple[float, int]] = {}
        for suite, task_values in task_summaries.items():
            sampled = [task_values[rng.randrange(len(task_values))] for _ in task_values]
            sampled_totals[suite] = (
                sum(item[0] for item in sampled),
                sum(item[1] for item in sampled),
            )
        est = _weighted_score_totals(sampled_totals, dataset)
        if est is not None and math.isfinite(est):
            estimates.append(est)
    if len(estimates) != BOOTSTRAP_RESAMPLES:
        return [None, None]
    estimates.sort()
    return [
        estimates[int(0.025 * len(estimates))],
        estimates[int(0.975 * len(estimates)) - 1],
    ]


def _cluster_score_differences(
    left: list[dict[str, Any]],
    right: list[dict[str, Any]],
    dataset: Dataset,
    *,
    ratio: bool = False,
    reasons: list[str] | None = None,
) -> tuple[float | None, list[float], list[str]]:
    """Weighted Crucible Score contrast of paired rows with a joint suite-task bootstrap.

    ``ratio=False`` gives weighted A minus weighted B. ``ratio=True`` gives weighted A over
    weighted B: the observed ratio and each replicate are computed from the same resampled
    suite-task clusters for both models, and need a positive weighted B. The observed value
    is None otherwise. If any replicate has a non-positive weighted B the ratio is undefined
    there, and dropping those draws would remove exactly the upper tail, so the CI is
    reported unavailable instead (conservative); the observed ratio is kept.

    When the CI is withheld and ``reasons`` is given, the reason is appended to it.

    Only suites with a positive weight contribute, to the estimate and to the returned
    pair count alike. Resampling is stratified by suite, so unless some contributing suite has
    two or more task clusters every replicate repeats the same tasks: the observed value is
    kept but the CI is unavailable.
    """

    def contrast(a_value: float | None, b_value: float | None) -> float | None:
        if (
            a_value is None
            or b_value is None
            or not (math.isfinite(a_value) and math.isfinite(b_value))
        ):
            return None
        if ratio:
            return _finite_divide(a_value, b_value)
        return _finite_float(a_value - b_value)

    def aggregate_failure(a_value: float | None, b_value: float | None) -> bool:
        if a_value is None or b_value is None:
            return True
        if not (math.isfinite(a_value) and math.isfinite(b_value)):
            return True
        return not ratio or b_value > 0

    def keys(row: dict[str, Any]) -> tuple[Any, ...]:
        return (
            row["suite"],
            row["task_id"],
            row["thinking"],
            row["seed_set"],
            row.get("pairing_seed"),
        )

    lm = {keys(row): row for row in left}
    rm = {keys(row): row for row in right}
    positive = _positive_score_suites(dataset)
    common = sorted((set(lm) & set(rm)), key=str)
    pairs = [(lm[key], rm[key]) for key in common if str(key[0]) in positive]
    observed_left = _weighted_score([pair[0] for pair in pairs], dataset)
    observed_right = _weighted_score([pair[1] for pair in pairs], dataset)
    observed = contrast(observed_left, observed_right)
    by_suite_task: dict[str, dict[str, list[tuple[dict[str, Any], dict[str, Any]]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for pair in pairs:
        by_suite_task[str(pair[0]["suite"])][str(pair[0]["task_id"])].append(pair)
    if not by_suite_task:
        return observed, [], []
    if not _suite_bootstrap_varies([len(tasks) for tasks in by_suite_task.values()]):
        # Resampling is stratified by suite, so with no suite holding two task clusters
        # every replicate repeats the same tasks: keep the estimate, report no CI.
        if reasons is not None:
            if observed is None and aggregate_failure(observed_left, observed_right):
                reasons.append(
                    "undefined estimate: aggregate not representable "
                    f"({len(pairs)} matched pairs); {NO_CI_NO_SUITE_VARIES}"
                )
            else:
                reasons.append(NO_CI_NO_SUITE_VARIES)
        return (
            observed,
            cast(list[float], [None, None]),
            [str(pair[0]["task_id"]) for pair in pairs],
        )
    task_summaries: dict[str, list[tuple[float, int, float, int]]] = {}
    for suite, tasks in by_suite_task.items():
        task_summaries[suite] = [
            (
                sum(float(pair[0]["score"]) for pair in task_pairs),
                len(task_pairs),
                sum(float(pair[1]["score"]) for pair in task_pairs),
                len(task_pairs),
            )
            for task_pairs in tasks.values()
        ]
    rng = random.Random(BOOTSTRAP_SEED)
    estimates: list[float] = []
    nonfinite = 0
    for _ in range(BOOTSTRAP_RESAMPLES):
        sampled_totals: dict[str, tuple[float, int, float, int]] = {}
        for suite, task_values in task_summaries.items():
            sampled = [task_values[rng.randrange(len(task_values))] for _ in task_values]
            sampled_totals[suite] = (
                sum(item[0] for item in sampled),
                sum(item[1] for item in sampled),
                sum(item[2] for item in sampled),
                sum(item[3] for item in sampled),
            )
        a_score = _weighted_score_totals(
            {suite: (values[0], values[1]) for suite, values in sampled_totals.items()}, dataset
        )
        b_score = _weighted_score_totals(
            {suite: (values[2], values[3]) for suite, values in sampled_totals.items()}, dataset
        )
        estimate = contrast(a_score, b_score)
        if estimate is not None:
            estimates.append(estimate)
        elif aggregate_failure(a_score, b_score):
            nonfinite += 1
    undefined = BOOTSTRAP_RESAMPLES - len(estimates)
    estimates.sort()
    ci = (
        [estimates[int(0.025 * len(estimates))], estimates[int(0.975 * len(estimates)) - 1]]
        if estimates and not undefined and observed is not None
        else [None, None]
    )
    if undefined and reasons is not None:
        if nonfinite:
            reasons.append(
                f"no confidence interval: undefined estimates in {undefined} of "
                f"{BOOTSTRAP_RESAMPLES} bootstrap draws "
                f"({undefined - nonfinite} denominator nonpositive; "
                f"{nonfinite} aggregate not representable)"
            )
        else:
            reasons.append(_no_ci_undefined_draws(undefined))
    elif observed is None and reasons is not None:
        reasons.append(
            "undefined estimate: aggregate not representable "
            f"({len(pairs)} matched pairs); whole confidence interval withheld"
        )
    return observed, cast(list[float], ci), [str(pair[0]["task_id"]) for pair in pairs]


def _cluster_ratio(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    value: Callable[[dict[str, Any]], float],
    reasons: list[str] | None = None,
) -> tuple[float | None, list[float | None], int]:
    """Ratio of summed paired values with one joint, suite-task cluster bootstrap.

    The observed ratio keeps every pair, zero-denominator pairs included, and needs a
    positive summed denominator. A replicate whose summed denominator is not positive has no
    ratio; discarding such draws would bias the interval (they are exactly the upper tail),
    so if any draw is undefined the CI is reported unavailable (conservative). When the CI
    is withheld and ``reasons`` is given, the reason is appended to it.
    """
    if not pairs:
        return None, [None, None], 0
    numerators = [value(pair[0]) for pair in pairs]
    denominators = [value(pair[1]) for pair in pairs]
    observed = _finite_ratio(numerators, denominators)
    if observed is None:
        if reasons is not None:
            reasons.append(f"undefined estimate: {_ratio_failure(numerators, denominators)}")
        return None, [None, None], len(pairs)
    clusters: dict[tuple[str, str], list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
    for pair in pairs:
        clusters[(str(pair[0]["suite"]), str(pair[0]["task_id"]))].append(pair)
    cluster_keys = sorted(clusters)
    if len(cluster_keys) < 2:
        # One task cluster: every replicate repeats it, so no interval is estimated.
        if reasons is not None:
            reasons.append(NO_CI_FEW_CLUSTERS)
        return observed, [None, None], len(pairs)
    rng = random.Random(BOOTSTRAP_SEED)
    estimates: list[float] = []
    nonfinite = 0
    for _ in range(BOOTSTRAP_RESAMPLES):
        sampled = [
            pair
            for _ in cluster_keys
            for pair in clusters[cluster_keys[rng.randrange(len(cluster_keys))]]
        ]
        sampled_numerators = [value(pair[0]) for pair in sampled]
        sampled_denominators = [value(pair[1]) for pair in sampled]
        estimate = _finite_ratio(sampled_numerators, sampled_denominators)
        if estimate is not None:
            estimates.append(estimate)
        elif _ratio_failure(sampled_numerators, sampled_denominators) != (
            "ratio denominator nonpositive"
        ):
            nonfinite += 1
    undefined = BOOTSTRAP_RESAMPLES - len(estimates)
    estimates.sort()
    ci: list[float | None] = (
        [estimates[int(0.025 * len(estimates))], estimates[int(0.975 * len(estimates)) - 1]]
        if estimates and not undefined
        else [None, None]
    )
    if undefined and reasons is not None:
        if nonfinite:
            reasons.append(
                f"no confidence interval: undefined estimates in {undefined} of "
                f"{BOOTSTRAP_RESAMPLES} bootstrap draws "
                f"({undefined - nonfinite} denominator nonpositive; "
                f"{nonfinite} aggregate not representable)"
            )
        else:
            reasons.append(_no_ci_undefined_draws(undefined))
    return observed, ci, len(pairs)


def _cluster_speed_ratio(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    reasons: list[str] | None = None,
) -> tuple[float | None, list[float | None], int]:
    """Ratio of paired mean speeds with one joint, suite-task cluster bootstrap."""
    valid_pairs = [
        pair
        for pair in pairs
        if _is_valid_speed_row(pair[0])
        and _is_valid_speed_row(pair[1])
        and float(pair[1].get("tok_per_s", 0)) > 0
    ]
    if not valid_pairs:
        return None, [None, None], 0
    undefined = sum(
        _finite_divide(float(pair[0]["tok_per_s"]), float(pair[1]["tok_per_s"])) is None
        for pair in valid_pairs
    )
    observed, ci, count = _cluster_ratio(valid_pairs, lambda row: float(row["tok_per_s"]), reasons)
    if undefined:
        if reasons is not None:
            reasons.append(
                f"no confidence interval: per-pair quotient not representable in {undefined} pairs"
            )
        ci = [None, None]
    return observed, ci, count


def _cluster_score_ratio(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    reasons: list[str] | None = None,
) -> tuple[float | None, list[float | None], int]:
    """Ratio of summed configured value scores (0-100 scale) for non-speed metrics."""
    return _cluster_ratio(pairs, lambda row: 100.0 * float(row["score"]), reasons)


def _efficiency(rows: list[dict[str, Any]]) -> dict[str, Any]:
    speed = [row for row in rows if _is_valid_speed_row(row)]
    s6_runs = sum(
        1 for row in rows if row.get("suite") == "s6_efficiency" and row.get("error") is None
    )
    ttft = [value for row in rows if (value := _valid_ttft(row)) is not None]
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
        "gen_tok_per_s": _finite_mean([float(row["tok_per_s"]) for row in speed]),
        "ttft_s": _finite_mean(ttft),
        "peak_vram_gb": _finite_mean([x for x in vram if isinstance(x, (int, float))]),
        "offload_layers": _finite_mean([x for x in offload if isinstance(x, (int, float))]),
        "tokens_per_correct": _finite_divide(token_total, len(correct)) if correct else None,
        "excluded_speed_records": len(rows) - len(speed),
        "runs": s6_runs or None,
    }


def _telemetry_warnings(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Explain unavailable admitted telemetry without changing speed exclusions."""
    warnings: list[dict[str, Any]] = []
    for label in sorted({str(row["model_label"]) for row in records}):
        rows = [row for row in records if row["model_label"] == label]
        metrics = _efficiency(rows)
        for metric in ("peak_vram_gb", "offload_layers", "tokens_per_correct"):
            if metrics[metric] is not None:
                continue
            if metric == "tokens_per_correct":
                contributing = [
                    row
                    for row in rows
                    if row.get("suite") != "s6_efficiency" and row.get("error") is None
                ]
                unavailable = any(float(row["score"]) == 1 for row in contributing)
            else:
                contributing = [
                    row
                    for row in rows
                    if isinstance(row.get("server_stats"), dict)
                    and isinstance(row["server_stats"].get(metric), (int, float))
                ]
                unavailable = bool(contributing)
            if unavailable:
                path = f"efficiency/{label}/{metric}"
                warnings.append(
                    {
                        "code": "aggregate_not_representable",
                        "source": path,
                        "path": path,
                        "count": len(contributing),
                        "message": (
                            f"{path}: aggregate not representable "
                            f"({len(contributing)} contributing records)"
                        ),
                    }
                )
    return warnings


def _fairness(
    dataset: Dataset,
    label_a: str,
    label_b: str,
    records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Check the configured environment identity before speed comparisons.

    ``records`` limits the check to the rows that supply the compared values: callers pass the
    speed-eligible rows (of one thinking mode, or pooled), so an excluded timeout from another
    engine does not withhold a comparison whose means never used it. By default every record
    of the two models is checked.
    """
    source = dataset.records if records is None else records
    rows_a = [row for row in source if row["model_label"] == label_a]
    rows_b = [row for row in source if row["model_label"] == label_b]
    if not dataset.study.fairness.same_engine_required:
        return {"comparable": True, "reason": "same_engine_required is disabled"}
    fields = ("engine", "engine_version", "backend_version")
    identities = [
        {field: row.get("env", {}).get(field) for field in fields} for row in rows_a + rows_b
    ]
    if not rows_a or not rows_b:
        return {"comparable": False, "reason": "no speed-eligible records for both models"}
    if any(any(value is None for value in identity.values()) for identity in identities):
        return {
            "comparable": False,
            "reason": "missing engine, engine_version, or backend_version identity",
        }
    if len({tuple(identity.values()) for identity in identities}) != 1:
        return {"comparable": False, "reason": "engine, engine_version, or backend_version differs"}
    return {"comparable": True, "reason": "environment identity matches"}


def _hypotheses(dataset: Dataset) -> list[dict[str, Any]]:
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
        fairness = (
            _fairness(dataset, a, b, _speed_rows(dataset.records))
            if check.metric == "gen_tok_per_s"
            else {"comparable": True}
        )
        mode_rows: list[dict[str, Any]] = []
        common_modes = [
            mode
            for mode in (True, False)
            if any(
                row["model_label"] == a and bool(row["thinking"]) == mode for row in dataset.records
            )
            and any(
                row["model_label"] == b and bool(row["thinking"]) == mode for row in dataset.records
            )
        ]
        pooled_left = [
            row
            for row in dataset.records
            if row["model_label"] == a and bool(row["thinking"]) in common_modes
        ]
        pooled_right = [
            row
            for row in dataset.records
            if row["model_label"] == b and bool(row["thinking"]) in common_modes
        ]

        metric = check.metric
        if not is_supported_hypothesis_metric(metric, dataset.study.suites):
            # Fail closed for configurations saved before validation refused these metrics
            # (for example ttft_s or peak_vram_gb): never fall back to score evidence.
            raise AnalysisError(unsupported_metric_message(hypothesis.id, metric))
        score_suites = _positive_score_suites(dataset)
        # A suite id as the metric restricts every input to that suite before pairing.
        # Built-in metrics win over a suite that happens to share their name.
        suite_metric = (
            metric
            if metric in dataset.study.suites and metric not in SUPPORTED_HYPOTHESIS_METRICS
            else None
        )
        if metric == "crucible_score":
            pooled_left = [row for row in pooled_left if row["suite"] in score_suites]
            pooled_right = [row for row in pooled_right if row["suite"] in score_suites]
        elif suite_metric is not None:
            pooled_left = [row for row in pooled_left if row["suite"] == suite_metric]
            pooled_right = [row for row in pooled_right if row["suite"] == suite_metric]

        def paired_values(
            left_rows: list[dict[str, Any]],
            right_rows: list[dict[str, Any]],
            *,
            ratio_check: bool = ratio,
            metric_check: str = metric,
        ) -> tuple[list[float], list[str]]:
            def keyed(rows: list[dict[str, Any]]) -> dict[tuple[Any, ...], dict[str, Any]]:
                return {
                    (
                        row["suite"],
                        row["task_id"],
                        row["thinking"],
                        row["seed_set"],
                        row.get("pairing_seed"),
                    ): row
                    for row in rows
                }

            left_by_key = keyed(left_rows)
            right_by_key = keyed(right_rows)
            samples: list[float] = []
            task_ids: list[str] = []
            for key in sorted(set(left_by_key) & set(right_by_key), key=str):
                left_row, right_row = left_by_key[key], right_by_key[key]
                if metric_check == "gen_tok_per_s" and (
                    not _is_valid_speed_row(left_row) or not _is_valid_speed_row(right_row)
                ):
                    continue
                left_value = (
                    float(left_row.get("tok_per_s", 0))
                    if metric_check == "gen_tok_per_s"
                    else 100.0 * float(left_row["score"])
                )
                right_value = (
                    float(right_row.get("tok_per_s", 0))
                    if metric_check == "gen_tok_per_s"
                    else 100.0 * float(right_row["score"])
                )
                if ratio_check and right_value <= 0:
                    continue
                sample = (
                    _finite_divide(left_value, right_value)
                    if ratio_check
                    else _finite_float(left_value - right_value)
                )
                # Retain the undefined sample rather than trimming its tail.
                samples.append(sample if sample is not None else math.nan)
                # Cluster by suite and task, as the cluster count and ratio bootstrap do: two
                # suites may share a task id.
                task_ids.append(_cluster_id(key[0], key[1]))
            return samples, task_ids

        def pair_map(rows: list[dict[str, Any]]) -> dict[tuple[Any, ...], dict[str, Any]]:
            mapped: dict[tuple[Any, ...], dict[str, Any]] = {}
            for row in rows:
                key = (
                    row["suite"],
                    row["task_id"],
                    row["thinking"],
                    row["seed_set"],
                    row.get("pairing_seed"),
                )
                if key in mapped:
                    raise AnalysisError(f"duplicate pairing key: {key!r}")
                mapped[key] = row
            return mapped

        left_pairs = pair_map(pooled_left)
        right_pairs = pair_map(pooled_right)
        common_keys = sorted(set(left_pairs) & set(right_pairs), key=str)
        valid_pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
        excluded_pairs = 0
        for key in common_keys:
            lrow, rrow = left_pairs[key], right_pairs[key]
            if metric == "crucible_score" and lrow["suite"] not in score_suites:
                continue
            if metric == "gen_tok_per_s" and (
                not _is_valid_speed_row(lrow) or not _is_valid_speed_row(rrow)
            ):
                excluded_pairs += 1
                continue
            valid_pairs.append((lrow, rrow))

        def value(row: dict[str, Any], metric_check: str = metric) -> float:
            return (
                float(row.get("tok_per_s", 0))
                if metric_check == "gen_tok_per_s"
                else 100.0 * float(row["score"])
            )

        values: list[float | None] = (
            [
                _finite_mean([value(pair[0]) for pair in valid_pairs]),
                _finite_mean([value(pair[1]) for pair in valid_pairs]),
            ]
            if valid_pairs and not ratio
            else [
                _finite_mean([value(pair[0]) for pair in valid_pairs]),
                _finite_mean([value(pair[1]) for pair in valid_pairs]),
            ]
            if valid_pairs and ratio and sum(value(pair[1]) for pair in valid_pairs) > 0
            else [None, None]
        )

        for mode in common_modes:
            left = [
                row
                for row in dataset.records
                if row["model_label"] == a and bool(row["thinking"]) == mode
            ]
            right = [
                row
                for row in dataset.records
                if row["model_label"] == b and bool(row["thinking"]) == mode
            ]
            if metric == "crucible_score":
                left = [row for row in left if row["suite"] in score_suites]
                right = [row for row in right if row["suite"] in score_suites]
            elif suite_metric is not None:
                left = [row for row in left if row["suite"] == suite_metric]
                right = [row for row in right if row["suite"] == suite_metric]
            mode_ci: list[float | None]
            if metric == "crucible_score":
                mode_observed, raw_mode_ci, mode_task_ids = _cluster_score_differences(
                    left, right, dataset, ratio=ratio
                )
                mode_ci = cast(list[float | None], raw_mode_ci)
                mode_diff = mode_observed
                mode_n = len(mode_task_ids)
            else:
                mode_pairs = []
                lmap, rmap = pair_map(left), pair_map(right)
                for key in sorted(set(lmap) & set(rmap), key=str):
                    lrow, rrow = lmap[key], rmap[key]
                    if metric == "gen_tok_per_s" and (
                        not _is_valid_speed_row(lrow) or not _is_valid_speed_row(rrow)
                    ):
                        continue
                    mode_pairs.append((lrow, rrow))
                mode_n = len(mode_pairs)
                if ratio and metric == "gen_tok_per_s":
                    mode_diff, mode_ci, mode_n = _cluster_speed_ratio(mode_pairs)
                elif ratio:
                    mode_diff, mode_ci, mode_n = _cluster_score_ratio(mode_pairs)
                else:
                    mode_values = [value(lrow) - value(rrow) for lrow, rrow in mode_pairs]
                    mode_diff = _finite_mean(mode_values)
                    task_ids = [
                        _cluster_id(left_row["suite"], left_row["task_id"])
                        for left_row, _ in mode_pairs
                    ]
                    mode_ci = cast(list[float | None], bootstrap_ci(mode_values, task_ids=task_ids))
                    if _task_clusters(mode_pairs) < 2:
                        mode_ci = [None, None]
            mode_rows.append(
                {
                    "label": "on" if mode else "off",
                    "n": mode_n,
                    "diff": mode_diff,
                    "ci": mode_ci,
                }
            )
        diffs, task_ids = paired_values(pooled_left, pooled_right)
        observed_diffs = diffs
        ratio_n: int | None = None
        ci: list[float | None]
        ci_reasons: list[str] = []
        if metric == "crucible_score":
            score_left = [p[0] for p in valid_pairs]
            score_right = [p[1] for p in valid_pairs]
            observed, cluster_ci, task_ids = _cluster_score_differences(
                score_left, score_right, dataset, ratio=ratio, reasons=ci_reasons
            )
            ci = cast(list[float | None], cluster_ci)
            values = [
                _weighted_score(score_left, dataset),
                _weighted_score(score_right, dataset),
            ]
        elif ratio and valid_pairs:
            ratio_helper = (
                _cluster_speed_ratio if metric == "gen_tok_per_s" else _cluster_score_ratio
            )
            observed, ci, ratio_n = ratio_helper(valid_pairs, ci_reasons)
        else:
            ci = cast(
                list[float | None], bootstrap_ci(diffs, task_ids=task_ids, reasons=ci_reasons)
            )
            if _task_clusters(valid_pairs) < 2:
                ci = [None, None]
            observed = (
                _finite_float(values[0] - values[1])
                if values[0] is not None and values[1] is not None
                else None
            )
        if (
            values[0] is None
            or values[1] is None
            or (ratio and values[1] <= 0)
            or not fairness.get("comparable", True)
        ):
            verdict = "inconclusive"
            reason = (
                fairness.get("reason", "insufficient data or non-positive ratio denominator")
                if not fairness.get("comparable", True)
                else (
                    "insufficient data or non-positive ratio denominator"
                    if ratio
                    else "insufficient data"
                )
            )
            observed = None
        else:
            ci_lo, ci_hi = ci[0], ci[1]
            no_ci = ci_lo is None or ci_hi is None
            crosses = ci_lo is None or ci_hi is None or ci_lo <= threshold <= ci_hi
            ci_side = (
                _passes(ci[0], op, threshold)
                if ci[0] is not None and ci[1] is not None and not crosses
                else None
            )
            verdict = "inconclusive" if crosses else ("supported" if ci_side else "rejected")
            reason = (
                (ci_reasons[0] if ci_reasons else NO_CI_FEW_CLUSTERS)
                if no_ci
                else "confidence interval crosses threshold"
                if crosses
                else "threshold comparison"
            )
        output.append(
            {
                "id": hypothesis.id,
                "text": hypothesis.text,
                "metric": check.metric,
                "compare": [a, b],
                "expect": check.expect,
                "observed": observed,
                "threshold": threshold,
                "ci": ci,
                "values": {"a": values[0], "b": values[1]},
                "evidence": [
                    {
                        "label": "pooled",
                        "n": len(task_ids)
                        if metric == "crucible_score"
                        else ratio_n
                        if ratio_n is not None
                        else len(observed_diffs),
                        "ci": ci,
                    }
                ]
                + mode_rows,
                "verdict": verdict,
                "reason": reason,
                "excluded_pairs": excluded_pairs,
            }
        )
    return output


def analyze_dataset(
    dataset: Dataset,
    *,
    inputs_fingerprint: str | None = None,
    analysis_version: str | None = None,
    requested_run_id: str | None = None,
) -> dict[str, Any]:
    """Compute and persist the complete deterministic summary and Markdown artifacts.

    With ``analysis_version`` (as ``analyze_study`` passes it) the summary also records the
    engine version and the requested scope (``{"kind": "pooled"}`` or ``{"kind": "run",
    "run_id": ...}``), additive metadata written in the same atomic publication. The scope is
    what was asked for; ``run_id`` stays the run that supplied the data.
    """
    preflight_artifact_destinations(
        dataset.analysis_dir,
        dataset.study_name,
        requested_run_id,
        results_dir=dataset.analysis_dir.parent.parent,
    )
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
        score = _finite_weighted_mean(available) if available else None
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
                "ci": _weighted_score_ci(rows, dataset),
                "n": aggregate["n"],
                "pass_rate": aggregate["pass_rate"],
                "errors": aggregate["errors"],
                "error_total": sum(aggregate["errors"].values()),
                "tags": metadata["tags"],
                "efficiency": _efficiency([row for row in records if row["model_label"] == label]),
            }
        )
    comparisons: list[dict[str, Any]] = []
    raw_ps: list[float] = []
    # Exact-pass net discordance (A passes and B fails, minus the reverse) of each row.
    legacy_nets: dict[int, int] = {}
    for comparison in dataset.study.comparisons:
        comparison_records: list[dict[str, Any]] = []
        for suite in dataset.study.suites:
            left_rows = [
                row
                for row in records
                if row["model_label"] == comparison.a and row["suite"] == suite
            ]
            right_rows = [
                row
                for row in records
                if row["model_label"] == comparison.b and row["suite"] == suite
            ]
            diffs, discordant, task_ids, cluster_net = _paired_with_clusters(left_rows, right_rows)
            ci = bootstrap_ci(diffs, task_ids=task_ids)
            # Task-cluster test: repeated seeds and modes of one task are one unit.
            p = _cluster_mcnemar_p(cluster_net)
            item = {
                "id": comparison.id,
                "a": comparison.a,
                "b": comparison.b,
                "question": comparison.question,
                "suite": suite,
                "diff": sum(diffs) / len(diffs) if diffs else None,
                "ci": ci,
                "p": p,
                # Field name kept for compatibility: since analysis v12 (wp6-analysis-v12) it
                # holds the task-cluster sign-flip p (== exact McNemar only with one pair per
                # task), the same value as "p"; before v12 it was a pair-level McNemar p.
                "mcnemar_p": p,
                "discordant": discordant,
                "n": len(diffs),
                "verdict": "no_significant_difference",
                "fairness": _fairness(
                    dataset, comparison.a, comparison.b, _speed_rows(dataset.records)
                ),
            }
            legacy_nets[id(item)] = sum(cluster_net.values())
            comparison_records.append(item)
        comparisons.extend(comparison_records)
        eligible = [item for item in comparison_records if item["n"] > 0]
        raw_ps.extend(item["p"] for item in eligible)
    eligible_comparisons = [item for item in comparisons if item["n"] > 0]
    for comp_record, p_holm in zip(eligible_comparisons, _holm(raw_ps), strict=True):
        comp_record["p_holm"] = p_holm
        if comp_record["n"] < 2 or comp_record["ci"][0] is None or comp_record["ci"][1] is None:
            # One task cluster (or one pair) gives no CI: no directional verdict, whatever
            # the McNemar p-value says.
            comp_record["verdict"] = "insufficient_data"
        elif (
            comp_record["ci"][0] is not None
            and comp_record["ci"][1] is not None
            and not (comp_record["ci"][0] <= 0 <= comp_record["ci"][1])
            and p_holm < 0.05
        ):
            verdict, reason = _directional_verdict(
                comp_record["diff"], legacy_nets[id(comp_record)]
            )
            comp_record["verdict"] = verdict
            if reason is not None:
                comp_record["reason"] = reason
        else:
            comp_record["verdict"] = "no_significant_difference"
    for comp_record in comparisons:
        comp_record.setdefault("p_holm", None)
        if comp_record["n"] == 0:
            comp_record["verdict"] = "insufficient_data"
    errors = dict(sorted(Counter(str(row["error"]) for row in records if row.get("error")).items()))
    thinking_effect: dict[str, Any] = {}
    for label in sorted(dataset.models):
        on = [row for row in records if row["model_label"] == label and row["thinking"]]
        off = [row for row in records if row["model_label"] == label and not row["thinking"]]
        on_by_key = {
            (row["suite"], row["task_id"], row["seed_set"], row.get("pairing_seed")): row
            for row in on
        }
        off_by_key = {
            (row["suite"], row["task_id"], row["seed_set"], row.get("pairing_seed")): row
            for row in off
        }
        keys = sorted(set(on_by_key) & set(off_by_key))
        deltas = [float(on_by_key[key]["score"]) - float(off_by_key[key]["score"]) for key in keys]
        latency_deltas = [
            on_latency - off_latency
            for key in keys
            if math.isfinite(on_latency := float(on_by_key[key].get("latency_s", 0)))
            and math.isfinite(off_latency := float(off_by_key[key].get("latency_s", 0)))
        ]
        format_deltas = [
            float(on_by_key[key].get("error") == "parse_error")
            - float(off_by_key[key].get("error") == "parse_error")
            for key in keys
        ]
        thinking_effect[label] = {
            "score_delta": sum(deltas) / len(deltas) if deltas else None,
            "latency_delta": sum(latency_deltas) / len(latency_deltas) if latency_deltas else None,
            "format_failure_delta": sum(format_deltas) / len(format_deltas)
            if format_deltas
            else None,
            "n": len(deltas),
            "latency_n": len(latency_deltas),
            "format_failure_n": len(format_deltas),
        }
    efficiency = {
        label: _efficiency([row for row in records if row["model_label"] == label])
        for label in sorted(dataset.models)
    }
    environments = [row.get("env", {}) for row in records if isinstance(row.get("env"), dict)]
    tag_scores: dict[str, list[float]] = defaultdict(list)
    for row in model_rows:
        tags = dataset.models.get(str(row["label"]), {}).get("tags", {})
        for key, value in tags.items():
            if row.get("score") is not None:
                tag_scores[f"{key}={value}"].append(float(row["score"]))
    tradeoff_points: list[dict[str, Any]] = []
    mode_groups: dict[tuple[str, bool], list[dict[str, Any]]] = defaultdict(list)
    for (label, mode, suite), mode_rows in groups.items():
        if suite != "s6_efficiency":
            mode_groups[(label, mode)].extend(mode_rows)
    for (label, mode), mode_rows in sorted(mode_groups.items()):
        telemetry = _efficiency(mode_rows)
        if telemetry.get("peak_vram_gb") is not None:
            tradeoff_points.append(
                {
                    "label": f"{label} / {'on' if mode else 'off'}",
                    "thinking": mode,
                    "score": _weighted_score(mode_rows, dataset),
                    "efficiency": telemetry,
                }
            )
    warnings = list(dataset.warnings)
    # Disclose the built-in precedence: a hypothesis metric that names a built-in metric
    # (for example crucible_score) uses it, even when a study suite has the same id.
    for hypothesis in dataset.study.hypotheses:
        metric = hypothesis.check.metric if hypothesis.check is not None else None
        if metric in SUPPORTED_HYPOTHESIS_METRICS and metric in dataset.study.suites:
            warnings.append(
                {
                    "code": "hypothesis_metric_is_builtin",
                    "message": (
                        f"Hypothesis metric {metric!r} is the built-in metric, not the suite "
                        "with the same id"
                    ),
                    "source": str(hypothesis.id),
                }
            )
    long_context: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for row in records:
        if row.get("suite") != "s3_longctx":
            continue
        raw_length = row.get("meta", {}).get("context_length")
        if raw_length is None:
            raw_length = row.get("meta", {}).get("length")
        if raw_length is None:
            raw_length = row.get("meta", {}).get("bucket")
        if raw_length is not None:
            length = _integer_length(raw_length)
            if length is None:
                warnings.append(
                    {
                        "code": "invalid_context_length",
                        "message": "Skipped non-integer context length",
                        "source": str(row["task_id"]),
                    }
                )
                continue
            long_context[(str(row["model_label"]), length)].append(row)
    long_context_points = [
        {
            "model": model,
            "length": length,
            "accuracy": sum(float(row["score"]) for row in rows) / len(rows),
            "n": len(rows),
        }
        for (model, length), rows in sorted(long_context.items())
    ]
    format_failures = []
    for row in model_rows:
        model_records = [item for item in records if item["model_label"] == row["label"]]
        n = len(model_records)
        parse_errors = sum(item.get("error") == "parse_error" for item in model_records)
        s5_records = [item for item in model_records if item.get("suite") == "s5_ifeval"]
        s5_failures = sum(item.get("error") is not None for item in s5_records)
        format_failures.append(
            {
                "model": row["label"],
                "parse_error_rate": parse_errors / n if n else None,
                "s5_format_failure_rate": s5_failures / len(s5_records) if s5_records else None,
                "n": n,
            }
        )
    reliability: list[dict[str, Any]] = []
    confidence_rows = []
    for row in records:
        meta = row.get("meta", {})
        confidence = next(
            (
                meta.get(key)
                for key in ("confidence", "predicted_probability", "probability")
                if meta.get(key) is not None
            ),
            None,
        )
        if confidence is not None:
            confidence_rows.append((float(confidence), float(row["score"])))
    for bucket in range(10):
        bucket_rows = [
            (confidence, score)
            for confidence, score in confidence_rows
            if bucket / 10 <= confidence < (bucket + 1) / 10 or (bucket == 9 and confidence == 1.0)
        ]
        if bucket_rows:
            reliability.append(
                {
                    "bin": bucket,
                    "confidence": sum(item[0] for item in bucket_rows) / len(bucket_rows),
                    "accuracy": sum(item[1] for item in bucket_rows) / len(bucket_rows),
                    "n": len(bucket_rows),
                }
            )
    lb_by_label = {str(item["label"]): item for item in model_rows}
    modes_present = sorted({bool(row["thinking"]) for row in records})
    modes_stats: dict[str, dict[str, Any]] = {"all": {}}
    for label in sorted(dataset.models):
        lb_row = lb_by_label[label]
        pooled_suites = {
            suite: _group_stats(
                [row for row in records if row["model_label"] == label and row["suite"] == suite]
            )
            for suite in quality_suites
            if any(row["model_label"] == label and row["suite"] == suite for row in records)
        }
        modes_stats["all"][label] = {
            "crucible": {
                "score": lb_row["score"],
                "ci": lb_row["ci"],
                "n": lb_row["n"],
                "pass_rate": lb_row["pass_rate"],
            },
            "suites": pooled_suites,
            "efficiency": efficiency[label],
        }
    for mode_bool in modes_present:
        mode_key = "on" if mode_bool else "off"
        modes_stats[mode_key] = {}
        for label in sorted(dataset.models):
            m_all = [
                row
                for row in records
                if row["model_label"] == label and bool(row["thinking"]) == mode_bool
            ]
            m_qual = [row for row in m_all if row["suite"] in quality_suites]
            m_suites = {
                suite: suite_stats[f"{label}|{mode_bool}|{suite}"]
                for suite in quality_suites
                if f"{label}|{mode_bool}|{suite}" in suite_stats
            }
            modes_stats[mode_key][label] = {
                "crucible": {
                    "score": _weighted_score(m_qual, dataset),
                    "ci": _weighted_score_ci(m_qual, dataset),
                    "n": len(m_qual),
                    "pass_rate": (
                        sum(float(row["score"]) == 1.0 for row in m_qual) / len(m_qual)
                        if m_qual
                        else None
                    ),
                },
                "suites": m_suites,
                "efficiency": _efficiency(m_all),
            }

    def _build_comp_summary(filter_mode: bool | None) -> list[dict[str, Any]]:
        filtered = (
            records
            if filter_mode is None
            else [row for row in records if bool(row["thinking"]) == filter_mode]
        )
        raw_rows: list[tuple[dict[str, Any], float, int]] = []
        grouped_out: list[dict[str, Any]] = []
        for comparison in dataset.study.comparisons:
            left_qual = [
                row
                for row in filtered
                if row["model_label"] == comparison.a and row["suite"] in quality_suites
            ]
            right_qual = [
                row
                for row in filtered
                if row["model_label"] == comparison.b and row["suite"] in quality_suites
            ]
            obs_diff, obs_ci, obs_task_ids = _cluster_score_differences(
                left_qual, right_qual, dataset
            )
            overall_p = None
            # Row identity is ``kind`` (and ``suite``), never the metric name: a suite may be
            # named like the overall metric. v15+; older summaries list the overall row first.
            overall_row: dict[str, Any] = {
                "kind": "overall",
                "suite": None,
                "metric": "crucible_score",
                "diff": obs_diff,
                "ci": obs_ci if len(obs_ci) == 2 else [None, None],
                "p": overall_p,
                "p_holm": None,
                "n": len(obs_task_ids),
                "verdict": "insufficient_data",
            }
            if (
                obs_diff is not None
                and len(obs_ci) == 2
                and obs_ci[0] is not None
                and obs_ci[1] is not None
            ):
                overall_row["verdict"] = (
                    ("a_higher" if obs_diff > 0 else "b_higher")
                    if not (obs_ci[0] <= 0 <= obs_ci[1])
                    else "no_significant_difference"
                )
            c_rows = [overall_row]
            for suite in quality_suites:
                s_left = [row for row in left_qual if row["suite"] == suite]
                s_right = [row for row in right_qual if row["suite"] == suite]
                s_diffs, _, s_tids, s_nets = _paired_with_clusters(s_left, s_right)
                s_ci = bootstrap_ci(s_diffs, task_ids=s_tids)
                # Repeated seeds (and, pooled, both modes) of a task are not independent
                # trials: the p-value treats each suite-task cluster as one unit.
                s_p = _cluster_mcnemar_p(s_nets)
                pts_ci = (
                    [100.0 * s_ci[0], 100.0 * s_ci[1]]
                    if s_ci[0] is not None and s_ci[1] is not None
                    else [None, None]
                )
                s_row: dict[str, Any] = {
                    "kind": "suite",
                    "suite": suite,
                    "metric": suite,
                    "diff": (100.0 * sum(s_diffs) / len(s_diffs)) if s_diffs else None,
                    "ci": pts_ci,
                    "p": s_p if s_diffs else None,
                    "p_holm": None,
                    "n": len(s_diffs),
                    # No CI (one task cluster): no directional verdict despite McNemar.
                    "verdict": "no_significant_difference"
                    if s_diffs and pts_ci[0] is not None
                    else "insufficient_data",
                }
                if s_diffs:
                    raw_rows.append((s_row, s_p, sum(s_nets.values())))
                c_rows.append(s_row)
            grouped_out.append(
                {
                    "id": comparison.id,
                    "a": comparison.a,
                    "b": comparison.b,
                    "question": comparison.question,
                    "rows": c_rows,
                    # Only the rows behind this mode's speed means, as _efficiency selects them.
                    "fairness": _fairness(
                        dataset, comparison.a, comparison.b, _speed_rows(filtered)
                    ),
                }
            )
        for (target_row, _, binary_net), adj_p in zip(
            raw_rows, _holm([p_val for _, p_val, _ in raw_rows]), strict=True
        ):
            target_row["p_holm"] = adj_p
            ci_lo, ci_hi = target_row["ci"][0], target_row["ci"][1]
            if (
                target_row["diff"] is not None
                and ci_lo is not None
                and ci_hi is not None
                and not (ci_lo <= 0 <= ci_hi)
                and adj_p < 0.05
            ):
                verdict, reason = _directional_verdict(target_row["diff"], binary_net)
                target_row["verdict"] = verdict
                if reason is not None:
                    target_row["reason"] = reason
        return grouped_out

    comparison_summaries: dict[str, list[dict[str, Any]]] = {"all": _build_comp_summary(None)}
    for mode_bool in modes_present:
        comparison_summaries["on" if mode_bool else "off"] = _build_comp_summary(mode_bool)

    summary: dict[str, Any] = {
        "study": dataset.study_name,
        "title": dataset.study.title,
        "run_id": dataset.run_id,
        "stub": False,
        "total_results": len(records),
        "models": models,
        "leaderboard": model_rows,
        "modes": modes_present,
        "modes_stats": modes_stats,
        "suite_stats": suite_stats,
        "comparisons": comparisons,
        "comparison_summaries": comparison_summaries,
        "hypotheses": [],
        "thinking_effect": thinking_effect,
        "errors": errors,
        "efficiency": efficiency,
        "seed_sets": sorted({str(row["seed_set"]) for row in records}),
        "hardware": sorted({str(env["hardware"]) for env in environments if env.get("hardware")}),
        "backend": sorted(
            {str(env["backend_version"]) for env in environments if env.get("backend_version")}
        ),
        "engine_version": sorted(
            {str(env["engine_version"]) for env in environments if env.get("engine_version")}
        ),
        "tag_groups": {
            key: sum(values) / len(values) for key, values in sorted(tag_scores.items())
        },
        "tradeoff_points": tradeoff_points,
        "charts": [],
        "source_files": list(dataset.source_files),
        "warnings": warnings,
        "surprises": _surprises(records),
        "long_context": long_context_points,
        "format_failures": format_failures,
        "reliability": reliability,
    }
    if inputs_fingerprint is not None:
        summary["inputs_fingerprint"] = inputs_fingerprint
    if analysis_version is not None:
        summary["analysis_version"] = analysis_version
        summary["requested_scope"] = (
            {"kind": "pooled"}
            if requested_run_id is None
            else {"kind": "run", "run_id": requested_run_id}
        )
    summary["hypotheses"] = _hypotheses(dataset)
    summary["warnings"].extend(_telemetry_warnings(records))
    for index, hypothesis in enumerate(summary["hypotheses"]):
        reason = hypothesis.get("reason", "")
        if "not representable" in reason:
            path = f"hypotheses/{index}"
            summary["warnings"].append(
                {
                    "code": "aggregate_not_representable",
                    "source": path,
                    "path": path,
                    "count": hypothesis["evidence"][0]["n"],
                    "message": reason,
                }
            )
    # Refuse invalid numerical output before any analysis artifact is published.
    strict_json_text(summary)
    directory = dataset.analysis_dir
    directory.mkdir(parents=True, exist_ok=True)
    atomic_write_text(directory / "leaderboard.md", _leaderboard_markdown(summary))
    atomic_write_text(directory / "hypotheses.md", _hypotheses_markdown(summary))
    atomic_write_text(
        directory / "surprises.md",
        "# Surprises\n\n" + summary["surprises"] + "\n",
    )
    from .charts import render_all

    summary["charts"] = render_all(
        study=dataset.study_name, results_dir=dataset.analysis_dir.parent.parent, summary=summary
    )
    atomic_write_json(directory / "summary.json", summary)
    return summary


def _leaderboard_markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# Leaderboard",
        "",
        "`Graded results` counts scored result records, not distinct tasks.",
        "",
        "| Label | Score | 95% CI | Graded results | Pass rate | Errors | tok/s |",
        "|---|---:|---|---:|---:|---:|---:|",
    ]
    for row in summary["leaderboard"]:
        efficiency = row["efficiency"]["gen_tok_per_s"]
        lines.append(
            f"| {row['label']} | {row['score']} | {row['ci'][0]}–{row['ci'][1]} | "
            f"{row['n']} | {row['pass_rate']} | {sum(row.get('errors', {}).values())} | "
            f"{efficiency} |"
        )
    return "\n".join(lines) + "\n"


def _hypotheses_markdown(summary: dict[str, Any]) -> str:
    return "# Hypotheses\n\n" + "\n".join(
        f"## {row['id']}: {row['text']}\n\n**Verdict:** {row['verdict']}\n\n"
        f"{row.get('reason', '')}\n"
        for row in summary["hypotheses"]
    )


__all__ = ["analyze_dataset", "bootstrap_ci", "parse_expect"]
