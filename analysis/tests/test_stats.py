"""WP4 statistics, expectation, fairness, and determinism coverage."""

from __future__ import annotations

import dataclasses
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest
from crucible.schema import ErrorType, Result, StudySpec

from analysis.load import AnalysisError
from analysis.stats import (
    BOOTSTRAP_RESAMPLES,
    DIRECTION_CONFLICT_REASON,
    _cluster_mcnemar_p,
    _directional_verdict,
    _paired,
    _paired_with_clusters,
    analyze_dataset,
    bootstrap_ci,
    parse_expect,
)

from .conftest import make_dataset, make_study, result


@pytest.mark.parametrize("value", [">=", "<=", ">", "<", ">=2", "<0.5", "ratio>=2", "ratio<1.5"])
def test_expect_grammar(value: str) -> None:
    ratio, operator, threshold = parse_expect(value)
    assert operator in {">=", "<=", ">", "<"}
    assert threshold == (
        0.0 if value in {">=", "<=", ">", "<"} else float(value.removeprefix("ratio").lstrip("<=>"))
    )
    assert ratio is value.startswith("ratio")


@pytest.mark.parametrize("value", ["", "ratio>=", "=1", ">-1", ">x", "==1"])
def test_expect_rejects_malformed(value: str) -> None:
    with pytest.raises(ValueError):
        parse_expect(value)


def test_bootstrap_is_10000_resamples_and_deterministic() -> None:
    assert BOOTSTRAP_RESAMPLES == 10_000
    first = bootstrap_ci([0.0, 1.0, 0.5])
    second = bootstrap_ci([0.0, 1.0, 0.5])
    assert first == second
    assert 0.0 <= first[0] <= first[1] <= 1.0
    # One value is one task cluster: no interval.
    assert bootstrap_ci([0.25]) == [None, None]
    assert bootstrap_ci([]) == [None, None]
    assert bootstrap_ci([0.0, 1.0, 1.0], task_ids=["a", "a", "b"]) == bootstrap_ci(
        [0.0, 1.0, 1.0], task_ids=["a", "a", "b"]
    )


def test_paired_rejects_duplicate_pairing_keys() -> None:
    row = result(label="A", score=1.0).model_dump(mode="json", exclude={"seed"})
    with pytest.raises(AnalysisError, match="duplicate pairing key"):
        _paired([row, dict(row)], [])


def test_paired_returns_task_ids_in_diff_order() -> None:
    left = result(label="A", score=1.0, seed=1).model_dump(mode="json", exclude={"seed"})
    right = result(label="B", score=0.0, seed=1).model_dump(mode="json", exclude={"seed"})
    diffs, _, task_ids = _paired([left], [right])
    assert diffs == [1.0]
    assert task_ids == [left["task_id"]]


def test_quality_weighting_excludes_s6_and_persists_artifacts(tmp_path: Path) -> None:
    study = make_study(suites=["quality", "other", "s6_efficiency"])
    study = study.model_copy(
        update={"score_weights": {"quality": 2.0, "other": 1.0, "s6_efficiency": 100.0}}
    )
    records = [
        result(label="A", score=1.0, suite="quality", seed=1),
        result(label="A", score=0.0, suite="other", seed=1),
        result(label="A", score=0.0, suite="s6_efficiency", seed=1, tok_per_s=100),
        result(label="B", score=0.0, suite="quality", seed=1),
        result(label="B", score=1.0, suite="other", seed=1),
    ]
    summary = analyze_dataset(make_dataset(tmp_path, records=records, study=study))
    assert summary["models"]["A"]["crucible_score"] == pytest.approx(200 / 3)
    assert "s6_efficiency" not in summary["models"]["A"]["metrics"]
    assert (tmp_path / "results/fixture/analysis/summary.json").exists()


def test_paired_diffs_mcnemar_and_holm_are_reported(tmp_path: Path) -> None:
    records = [
        result(label="A", score=1.0, seed=1),
        result(label="B", score=0.0, seed=1),
        result(label="A", score=0.0, seed=2),
        result(label="B", score=1.0, seed=2),
    ]
    summary = analyze_dataset(make_dataset(tmp_path, records=records))
    comparison = summary["comparisons"][0]
    assert comparison["diff"] == pytest.approx(0.0)
    assert comparison["discordant"] == {"a_pass_b_fail": 1, "a_fail_b_pass": 1}
    assert comparison["n"] == 2
    assert "p_holm" in comparison


def test_comparisons_are_per_suite_and_holm_family_spans_them(tmp_path: Path) -> None:
    study = make_study(suites=["quality", "other"])
    records = [
        result(label="A", score=1.0, suite=suite, seed=1) for suite in ("quality", "other")
    ] + [result(label="B", score=0.0, suite=suite, seed=1) for suite in ("quality", "other")]
    summary = analyze_dataset(make_dataset(tmp_path, records=records, study=study))
    assert {row["suite"] for row in summary["comparisons"]} == {"quality", "other"}
    assert all("mcnemar_p" in row and "p_holm" in row for row in summary["comparisons"])


def test_hypothesis_uses_ci_fairness_and_common_thinking_modes(tmp_path: Path) -> None:
    study = make_study(
        hypotheses=[
            {
                "id": "H1",
                "text": "A is faster",
                "check": {"metric": "gen_tok_per_s", "compare": ["A", "B"], "expect": ">=2"},
            }
        ]
    )
    records = []
    for mode in (True, False):
        records.extend(
            [
                result(
                    label="A",
                    score=0.5,
                    thinking=mode,
                    seed=1,
                    tok_per_s=10,
                    env={"engine": "x", "engine_version": "1", "backend_version": "1"},
                ).model_copy(update={"task_id": f"shared-{mode}"}),
                result(
                    label="B",
                    score=0.5,
                    thinking=mode,
                    seed=1,
                    tok_per_s=5,
                    env={"engine": "y", "engine_version": "1", "backend_version": "1"},
                ).model_copy(update={"task_id": f"shared-{mode}"}),
            ]
        )
    summary = analyze_dataset(make_dataset(tmp_path, records=records, study=study))
    hypothesis = summary["hypotheses"][0]
    assert hypothesis["verdict"] == "inconclusive"
    assert "engine" in hypothesis["reason"]
    assert {item["label"] for item in hypothesis["evidence"]} == {"pooled", "on", "off"}


@pytest.mark.parametrize(
    ("scores", "expect", "verdict"),
    [
        ([(1.0, 0.0), (1.0, 0.0)], ">=50", "supported"),
        ([(0.0, 1.0), (0.0, 1.0)], ">=50", "rejected"),
        # One task cluster: the observed value stays, but no CI and no directional verdict.
        ([(1.0, 0.0)], ">=50", "inconclusive"),
    ],
)
def test_hypothesis_metric_verdicts_use_metric_scale(
    tmp_path: Path, scores: list[tuple[float, float]], expect: str, verdict: str
) -> None:
    study = make_study(
        hypotheses=[
            {
                "id": "H1",
                "text": "A score hypothesis",
                "check": {"metric": "crucible_score", "compare": ["A", "B"], "expect": expect},
            }
        ]
    )
    records = []
    for seed, (score_a, score_b) in enumerate(scores, 1):
        records.extend(
            [
                result(label="A", score=score_a, seed=seed),
                result(label="B", score=score_b, seed=seed),
            ]
        )
    assert (
        analyze_dataset(make_dataset(tmp_path, records=records, study=study))["hypotheses"][0][
            "verdict"
        ]
        == verdict
    )


def test_hypothesis_ci_crossing_is_inconclusive(tmp_path: Path) -> None:
    study = make_study(
        hypotheses=[
            {
                "id": "H1",
                "text": "A score hypothesis",
                "check": {"metric": "crucible_score", "compare": ["A", "B"], "expect": ">=0"},
            }
        ]
    )
    records = [
        item
        for seed, scores in enumerate(((1.0, 0.0), (0.0, 1.0)), 1)
        for item in (
            result(label="A", score=scores[0], seed=seed),
            result(label="B", score=scores[1], seed=seed),
        )
    ]
    hypothesis = analyze_dataset(make_dataset(tmp_path, records=records, study=study))[
        "hypotheses"
    ][0]
    assert hypothesis["verdict"] == "inconclusive"
    assert hypothesis["ci"][0] <= 0 <= hypothesis["ci"][1]


def test_speed_hypothesis_excludes_errors_and_zero_throughput(tmp_path: Path) -> None:
    study = make_study(
        hypotheses=[
            {
                "id": "H1",
                "text": "A is faster",
                "check": {
                    "metric": "gen_tok_per_s",
                    "compare": ["A", "B"],
                    "expect": ">=1",
                },
            }
        ]
    )
    records = [
        result(label="A", score=0.5, seed=1, tok_per_s=50),
        result(label="B", score=0.5, seed=1, tok_per_s=40),
        result(label="A", score=0.5, seed=2, tok_per_s=0),
        result(label="B", score=0.5, seed=2, tok_per_s=40),
        result(label="A", score=0.5, seed=3, tok_per_s=50, error="timeout"),
        result(label="B", score=0.5, seed=3, tok_per_s=40),
    ]
    hypothesis = analyze_dataset(make_dataset(tmp_path, records=records, study=study))[
        "hypotheses"
    ][0]
    assert hypothesis["values"] == {"a": 50.0, "b": 40.0}
    assert hypothesis["excluded_pairs"] == 2


def test_ratio_hypothesis_bootstraps_heterogeneous_tasks(tmp_path: Path) -> None:
    study = make_study(
        hypotheses=[
            {
                "id": "H1",
                "text": "A is faster",
                "check": {
                    "metric": "gen_tok_per_s",
                    "compare": ["A", "B"],
                    "expect": "ratio>=1.1",
                },
            }
        ]
    )
    pairs = [(30, 10), (21, 20), (40, 30)]
    records = []
    for seed, (a_speed, b_speed) in enumerate(pairs, 1):
        task = f"heterogeneous-{seed}"
        records.extend(
            [
                result(label="A", score=0.5, seed=seed, tok_per_s=a_speed).model_copy(
                    update={"task_id": task}
                ),
                result(label="B", score=0.5, seed=seed, tok_per_s=b_speed).model_copy(
                    update={"task_id": task}
                ),
            ]
        )
    hypothesis = analyze_dataset(make_dataset(tmp_path, records=records, study=study))[
        "hypotheses"
    ][0]
    assert hypothesis["ci"][0] < hypothesis["observed"] < hypothesis["ci"][1]
    assert hypothesis["verdict"] == "inconclusive"
    assert hypothesis["values"]["a"] == pytest.approx(91 / 3)
    assert hypothesis["values"]["b"] == pytest.approx(60 / 3)


def test_ratio_hypothesis_zero_denominator_is_inconclusive(tmp_path: Path) -> None:
    study = make_study(
        hypotheses=[
            {
                "id": "H1",
                "text": "A is faster",
                "check": {
                    "metric": "gen_tok_per_s",
                    "compare": ["A", "B"],
                    "expect": "ratio>=1.1",
                },
            }
        ]
    )
    records = [
        result(label=label, score=0.5, seed=1, tok_per_s=0).model_copy(update={"task_id": "zero"})
        for label in ("A", "B")
    ]
    hypothesis = analyze_dataset(make_dataset(tmp_path, records=records, study=study))[
        "hypotheses"
    ][0]
    assert hypothesis["observed"] is None
    assert hypothesis["verdict"] == "inconclusive"


def test_comparison_single_and_empty_suites_are_insufficient_data(tmp_path: Path) -> None:
    study = make_study(suites=["quality", "empty"])
    records = [
        result(label="A", score=1.0, seed=1),
        result(label="B", score=0.0, seed=1),
    ]
    comparisons = analyze_dataset(make_dataset(tmp_path, records=records, study=study))[
        "comparisons"
    ]
    assert comparisons[0]["verdict"] == "insufficient_data"
    assert comparisons[1]["verdict"] == "insufficient_data"
    assert comparisons[1]["p_holm"] is None


def test_errors_and_missing_telemetry_are_separate(tmp_path: Path) -> None:
    records = [
        result(label="A", score=0.2, seed=1, error="timeout"),
        result(label="A", score=0.0, seed=2, error="parse_error"),
        _timed(result(label="A", score=1.0, seed=3, tok_per_s=12), latency=1.2, ttft=0.2),
    ]
    summary = analyze_dataset(make_dataset(tmp_path, records=records))
    assert summary["errors"] == {"parse_error": 1, "timeout": 1}
    assert summary["efficiency"]["A"]["gen_tok_per_s"] == 12


def test_fairness_and_thinking_effect_are_explicit(tmp_path: Path) -> None:
    records = [
        result(
            label="A",
            score=1.0,
            thinking=True,
            seed=1,
            env={"engine": "x", "engine_version": "1", "backend_version": "1"},
        ).model_copy(update={"task_id": "same-task"}),
        result(
            label="A",
            score=0.5,
            thinking=False,
            seed=1,
            env={"engine": "x", "engine_version": "1", "backend_version": "1"},
        ).model_copy(update={"task_id": "same-task"}),
        result(
            label="B",
            score=0.0,
            thinking=False,
            seed=1,
            env={"engine": "y", "engine_version": "1", "backend_version": "1"},
        ),
    ]
    summary = analyze_dataset(make_dataset(tmp_path, records=records))
    assert summary["thinking_effect"]["A"] == {
        "score_delta": 0.5,
        "latency_delta": 0.0,
        "format_failure_delta": 0.0,
        "n": 1,
        "latency_n": 1,
        "format_failure_n": 1,
    }
    assert summary["comparisons"][0]["fairness"]["comparable"] is False


def test_analysis_is_not_a_stub(tmp_path: Path) -> None:
    summary = analyze_dataset(make_dataset(tmp_path, records=[result(label="A", score=1.0)]))
    assert summary["stub"] is False


@pytest.mark.parametrize(
    "error", ["timeout", "parse_error", "api_error", "context_overflow", "tool_loop_limit"]
)
def test_every_frozen_error_type_is_counted(tmp_path: Path, error: ErrorType) -> None:
    summary = analyze_dataset(
        make_dataset(tmp_path, records=[result(label="A", score=0, error=error)])
    )
    assert summary["errors"] == {error: 1}


def test_leaderboard_weighted_ci_contains_point_estimate_with_unbalanced_suites(
    tmp_path: Path,
) -> None:
    study = make_study(suites=["small_high", "large_mid"])
    records = [
        result(label="A", score=1.0, suite="small_high", seed=1).model_copy(
            update={"task_id": f"sh-{idx}"}
        )
        for idx in range(4)
    ] + [
        result(
            label="A",
            score=0.6 if idx % 2 == 0 else 0.4,
            suite="large_mid",
            seed=1,
        ).model_copy(update={"task_id": f"lm-{idx}"})
        for idx in range(60)
    ]
    summary = analyze_dataset(make_dataset(tmp_path, records=records, study=study))
    row = next(item for item in summary["leaderboard"] if item["label"] == "A")
    assert row["score"] == pytest.approx(75.0)
    assert row["ci"][0] is not None and row["ci"][1] is not None
    assert row["ci"][0] <= row["score"] <= row["ci"][1]


def test_surprises_withholds_private_seed_set_output_refs(tmp_path: Path) -> None:
    public_rows = [
        result(label="A", score=0.0, seed=1, error="timeout").model_copy(
            update={
                "task_id": f"pub-task-{idx}",
                "seed_set": "public",
                "output_ref": f"outputs/run-public/pub-task-{idx}.json",
            }
        )
        for idx in range(6)
    ]
    private_rows = [
        result(label="A", score=0.0, seed=1, error="timeout").model_copy(
            update={
                "task_id": f"priv-task-{idx}",
                "seed_set": "private",
                "output_ref": f"outputs/run-private/priv-task-{idx}__sdeadbeef1234.json",
            }
        )
        for idx in range(6)
    ]
    summary = analyze_dataset(make_dataset(tmp_path, records=public_rows + private_rows))
    assert "pub-task-" in summary["surprises"]
    assert "priv-task-" not in summary["surprises"]
    assert "run-private" not in summary["surprises"]
    assert "sdeadbeef1234" not in summary["surprises"]


def test_surprises_round_robin_models_is_deterministic(tmp_path: Path) -> None:
    rows = [
        result(label=label, score=0.0, seed=index).model_copy(
            update={"task_id": f"{label}-{index}"}
        )
        for index in range(6)
        for label in ("A", "B")
    ]
    first = analyze_dataset(make_dataset(tmp_path, records=rows))["surprises"]
    second = analyze_dataset(make_dataset(tmp_path, records=rows))["surprises"]
    labels = [line.split(" / ", 1)[0][2:] for line in first.splitlines()]
    assert first == second
    assert labels[:6] == ["A", "B", "A", "B", "A", "B"]


def test_speed_excludes_sub_50ms_single_packet_decode_outliers(tmp_path: Path) -> None:
    study = make_study(
        hypotheses=[
            {
                "id": "H2",
                "text": "A >= 2x faster than B",
                "check": {"metric": "gen_tok_per_s", "compare": ["A", "B"], "expect": "ratio>=2"},
            }
        ]
    )
    records = (
        [
            result(label="A", score=1.0, seed=idx, tok_per_s=75.0, ttft_s=0.5).model_copy(
                update={"task_id": f"t-{idx}", "latency_s": 1.5}
            )
            for idx in range(1, 6)
        ]
        + [
            result(label="B", score=1.0, seed=idx, tok_per_s=30.0, ttft_s=0.5).model_copy(
                update={"task_id": f"t-{idx}", "latency_s": 1.5}
            )
            for idx in range(1, 5)
        ]
        + [
            # Single-packet sub-50ms decode burst (2ms decode window -> bogus 25,000 tok/s)
            result(label="B", score=1.0, seed=5, tok_per_s=25000.0, ttft_s=1.0).model_copy(
                update={"task_id": "t-5", "latency_s": 1.002}
            )
        ]
    )
    summary = analyze_dataset(make_dataset(tmp_path, records=records, study=study))
    assert summary["efficiency"]["A"]["gen_tok_per_s"] == pytest.approx(75.0)
    assert summary["efficiency"]["B"]["gen_tok_per_s"] == pytest.approx(30.0)
    assert summary["efficiency"]["B"]["excluded_speed_records"] == 1
    assert summary["hypotheses"][0]["verdict"] == "supported"


def test_mode_score_hypothesis_matches_clustered_comparison_and_mode_outputs(
    tmp_path: Path,
) -> None:
    study = make_study(
        hypotheses=[
            {
                "id": "H1",
                "text": "A scores higher",
                "check": {"metric": "crucible_score", "compare": ["A", "B"], "expect": ">=0"},
            }
        ]
    )
    records = []
    for mode in (True, False):
        for seed, (a_score, b_score) in enumerate(((1.0, 0.5), (0.0, 1.0), (1.0, 0.0)), 1):
            records.extend(
                [
                    result(label="A", score=a_score, thinking=mode, seed=seed),
                    result(label="B", score=b_score, thinking=mode, seed=seed),
                ]
            )
        for seed in (1, 2):
            records.extend(
                [
                    result(
                        label="A", score=1.0, suite="s6_efficiency", thinking=mode, seed=seed
                    ).model_copy(update={"task_id": f"eff-{mode}-{seed}"}),
                    result(
                        label="B", score=0.0, suite="s6_efficiency", thinking=mode, seed=seed
                    ).model_copy(update={"task_id": f"eff-{mode}-{seed}"}),
                ]
            )
    summary = analyze_dataset(make_dataset(tmp_path, records=records, study=study))
    assert summary["modes_stats"]["on"]["A"]["crucible"]["n"] == 3
    assert "gen_tok_per_s" in summary["modes_stats"]["on"]["A"]["efficiency"]
    # The pooled block carries the same pass rate as the leaderboard row it mirrors.
    leaderboard = {row["label"]: row for row in summary["leaderboard"]}
    for label in ("A", "B"):
        pooled = summary["modes_stats"]["all"][label]["crucible"]
        assert pooled["pass_rate"] == leaderboard[label]["pass_rate"]
        assert pooled["pass_rate"] is not None
    assert summary["modes_stats"]["all"]["A"]["crucible"]["pass_rate"] == 2 / 3
    h1 = {row["label"]: row for row in summary["hypotheses"][0]["evidence"]}
    pooled_comp = summary["comparison_summaries"]["all"][0]["rows"][0]
    assert h1["pooled"]["ci"] == pooled_comp["ci"]
    assert h1["pooled"]["n"] == pooled_comp["n"]
    for mode_label in ("on", "off"):
        comp = summary["comparison_summaries"][mode_label][0]["rows"][0]
        assert h1[mode_label]["diff"] == pytest.approx(comp["diff"])
        assert h1[mode_label]["ci"] == comp["ci"]
        assert h1[mode_label]["n"] == comp["n"]


def test_overall_points_comparison_has_no_mcnemar_p_and_empty_is_insufficient(
    tmp_path: Path,
) -> None:
    # One task (repeated seeds of the same task would still be one cluster): the observed
    # difference and pair count stay, but there is no CI and no overall winner.
    records = [result(label="A", score=0.5), result(label="B", score=0.0)] * 2
    one_task = make_dataset(tmp_path, records=records)
    for index, record in enumerate(one_task.records):
        record["pairing_seed"] = f"repeat-{index // 2}"
    summary = analyze_dataset(one_task)
    row = summary["comparison_summaries"]["off"][0]["rows"][0]
    assert row["diff"] == pytest.approx(50.0)
    assert row["n"] == 2
    assert row["ci"] == [None, None]
    assert row["p"] is None
    assert row["verdict"] == "insufficient_data"

    # Two task clusters with the same contrast: now a CI exists and a winner is reported.
    across_tasks = [
        result(label=label, score=score, seed=seed)
        for seed in (1, 2)
        for label, score in (("A", 0.5), ("B", 0.0))
    ]
    multi = analyze_dataset(make_dataset(tmp_path, records=across_tasks))
    multi_row = multi["comparison_summaries"]["off"][0]["rows"][0]
    assert multi_row["diff"] == pytest.approx(50.0)
    assert multi_row["ci"] == [pytest.approx(50.0), pytest.approx(50.0)]
    assert multi_row["verdict"] == "a_higher"

    empty = analyze_dataset(make_dataset(tmp_path, records=[]))
    empty_row = empty["comparison_summaries"]["all"][0]["rows"][0]
    assert empty_row["verdict"] == "insufficient_data"


def test_long_context_uses_bucket_and_warns_on_invalid_value(tmp_path: Path) -> None:
    rows = [
        result(label="A", score=1, suite="s3_longctx", seed=1).model_copy(
            update={"meta": {"bucket": 4096}}
        ),
        result(label="A", score=0, suite="s3_longctx", seed=2).model_copy(
            update={"meta": {"bucket": "not-a-length"}}
        ),
    ]
    summary = analyze_dataset(
        make_dataset(tmp_path, records=rows, study=make_study(suites=["quality", "s3_longctx"]))
    )
    assert summary["long_context"] == [{"model": "A", "length": 4096, "accuracy": 1.0, "n": 1}]
    assert any(w["code"] == "invalid_context_length" for w in summary["warnings"])


def test_h2_mode_ratio_is_ratio_of_means(tmp_path: Path) -> None:
    study = make_study(
        hypotheses=[
            {
                "id": "H2",
                "text": "A faster",
                "check": {"metric": "gen_tok_per_s", "compare": ["A", "B"], "expect": "ratio>=1"},
            }
        ]
    )
    records = []
    for seed, (av, bv) in enumerate(((20.0, 10.0), (100.0, 20.0)), 1):
        for label, speed in (("A", av), ("B", bv)):
            records.append(
                result(label=label, score=1, seed=seed, tok_per_s=speed, ttft_s=0.5).model_copy(
                    update={"latency_s": 1.0}
                )
            )
    records.extend(
        [
            result(label="A", score=1, seed=3, tok_per_s=400, ttft_s=0.5).model_copy(
                update={"task_id": "task-invalid-pair", "latency_s": 1.0}
            ),
            result(
                label="B", score=1, seed=3, tok_per_s=500, ttft_s=0.5, error="timeout"
            ).model_copy(update={"task_id": "task-invalid-pair", "latency_s": 1.0}),
        ]
    )
    summary = analyze_dataset(make_dataset(tmp_path, records=records, study=study))
    evidence = next(e for e in summary["hypotheses"][0]["evidence"] if e["label"] == "off")
    assert evidence["diff"] == pytest.approx(120 / 30)
    assert evidence["n"] == 2


def test_non_speed_ratio_hypothesis_uses_score_ratio_of_sums(tmp_path: Path) -> None:
    """A suite-metric ratio must use value scores, never tok_per_s."""
    study = make_study(
        hypotheses=[
            {
                "id": "H3",
                "text": "A scores higher on quality",
                "check": {"metric": "quality", "compare": ["A", "B"], "expect": "ratio>=1"},
            }
        ]
    )
    records = []
    # Speeds deliberately invert the score ordering; a speed-based ratio would be < 1.
    for seed, (score_a, score_b) in enumerate(((1.0, 0.5), (1.0, 0.0), (0.5, 0.5)), 1):
        for thinking in (False, True):
            records.extend(
                [
                    result(label="A", score=score_a, seed=seed, thinking=thinking, tok_per_s=5.0),
                    result(label="B", score=score_b, seed=seed, thinking=thinking, tok_per_s=50.0),
                ]
            )
    hypothesis = analyze_dataset(make_dataset(tmp_path, records=records, study=study))[
        "hypotheses"
    ][0]
    expected = (100 + 100 + 50) / (50 + 0 + 50)
    assert hypothesis["observed"] == pytest.approx(expected)
    # B's zero-score task makes the ratio undefined in some bootstrap draws (all three
    # resampled tasks are that task), so the interval is withheld rather than truncated.
    assert hypothesis["ci"] == [None, None]
    assert hypothesis["verdict"] == "inconclusive"
    assert "ratio denominator was not positive" in hypothesis["reason"]
    evidence = {item["label"]: item for item in hypothesis["evidence"]}
    # A pair whose denominator score is 0 still counts toward the ratio of sums.
    assert evidence["pooled"]["n"] == 6
    for mode in ("on", "off"):
        assert evidence[mode]["diff"] == pytest.approx(expected)
        assert evidence[mode]["n"] == 3


def test_non_speed_ratio_zero_score_denominator_is_inconclusive(tmp_path: Path) -> None:
    study = make_study(
        hypotheses=[
            {
                "id": "H3",
                "text": "ratio on zero scores",
                "check": {"metric": "quality", "compare": ["A", "B"], "expect": "ratio>=1"},
            }
        ]
    )
    records = [
        result(label="A", score=1.0, seed=1, tok_per_s=10.0),
        result(label="B", score=0.0, seed=1, tok_per_s=10.0),
    ]
    hypothesis = analyze_dataset(make_dataset(tmp_path, records=records, study=study))[
        "hypotheses"
    ][0]
    assert hypothesis["observed"] is None
    assert hypothesis["verdict"] == "inconclusive"
    off = next(item for item in hypothesis["evidence"] if item["label"] == "off")
    assert off["diff"] is None
    assert off["ci"] == [None, None]


def test_mode_grouped_suite_rows_report_n(tmp_path: Path) -> None:
    records = []
    for seed in (1, 2, 3):
        for thinking in (False, True):
            records.extend(
                [
                    result(label="A", score=1.0, seed=seed, thinking=thinking),
                    result(label="B", score=0.0, seed=seed, thinking=thinking),
                ]
            )
    summary = analyze_dataset(make_dataset(tmp_path, records=records))
    for family, expected in (("all", 6), ("on", 3), ("off", 3)):
        suite_rows = [
            row
            for row in summary["comparison_summaries"][family][0]["rows"]
            if row["metric"] != "crucible_score"
        ]
        quality = next(row for row in suite_rows if row["metric"] == "quality")
        assert quality["n"] == expected
        assert all("n" in row for row in suite_rows)


def _weighted_ratio_study(expect: str) -> StudySpec:
    return StudySpec.model_validate(
        {
            "name": "fixture",
            "title": "Fixture Study",
            "models": {"A": "model_a", "B": "model_b"},
            "thinking_modes": ["on", "off"],
            "suites": ["q1", "q2"],
            "seeds": {"public": [1], "private_env": None},
            "score_weights": {"q1": 3, "q2": 1},
            "comparisons": [{"id": "C1", "a": "A", "b": "B", "question": "compare"}],
            "hypotheses": [
                {
                    "id": "H1",
                    "text": "weighted score contrast",
                    "check": {"metric": "crucible_score", "compare": ["A", "B"], "expect": expect},
                }
            ],
        }
    )


def _weighted_ratio_records(b_q1: float = 0.5, b_q2: float = 1.0) -> list[Any]:
    records = []
    for thinking in (False, True):
        for seed in (1, 2, 3):
            records.extend(
                [
                    result(label="A", score=1.0, suite="q1", seed=seed, thinking=thinking),
                    result(label="B", score=b_q1, suite="q1", seed=seed, thinking=thinking),
                    result(label="A", score=0.0, suite="q2", seed=seed, thinking=thinking),
                    result(label="B", score=b_q2, suite="q2", seed=seed, thinking=thinking),
                ]
            )
    return records


def test_crucible_score_ratio_uses_weighted_scores_in_pooled_and_mode_evidence(
    tmp_path: Path,
) -> None:
    hypothesis = analyze_dataset(
        make_dataset(
            tmp_path, records=_weighted_ratio_records(), study=_weighted_ratio_study("ratio>=1.1")
        )
    )["hypotheses"][0]
    # Weighted: A = (3*100 + 1*0) / 4 = 75, B = (3*50 + 1*100) / 4 = 62.5, ratio 1.2.
    weighted_ratio = 75.0 / 62.5
    raw_ratio_of_sums = (100.0 + 0.0) / (50.0 + 100.0)  # unweighted, about 0.667
    assert hypothesis["values"] == {"a": pytest.approx(75.0), "b": pytest.approx(62.5)}
    assert hypothesis["observed"] == pytest.approx(weighted_ratio)
    assert hypothesis["observed"] != pytest.approx(raw_ratio_of_sums)
    assert hypothesis["observed"] != pytest.approx(75.0 - 62.5)
    # Every resampled replicate keeps the same per-suite scores, so the CI collapses.
    assert hypothesis["ci"] == [pytest.approx(weighted_ratio), pytest.approx(weighted_ratio)]
    assert hypothesis["verdict"] == "supported"
    evidence = {item["label"]: item for item in hypothesis["evidence"]}
    assert evidence["pooled"]["ci"] == hypothesis["ci"]
    for mode in ("on", "off"):
        assert evidence[mode]["diff"] == pytest.approx(weighted_ratio)
        assert evidence[mode]["ci"] == [
            pytest.approx(weighted_ratio),
            pytest.approx(weighted_ratio),
        ]


def test_crucible_score_difference_expectation_is_unchanged(tmp_path: Path) -> None:
    hypothesis = analyze_dataset(
        make_dataset(tmp_path, records=_weighted_ratio_records(), study=_weighted_ratio_study(">="))
    )["hypotheses"][0]
    assert hypothesis["observed"] == pytest.approx(12.5)
    evidence = {item["label"]: item for item in hypothesis["evidence"]}
    for mode in ("on", "off"):
        assert evidence[mode]["diff"] == pytest.approx(12.5)
    assert hypothesis["verdict"] == "supported"


def test_crucible_score_ratio_with_zero_weighted_denominator_is_inconclusive(
    tmp_path: Path,
) -> None:
    hypothesis = analyze_dataset(
        make_dataset(
            tmp_path,
            records=_weighted_ratio_records(b_q1=0.0, b_q2=0.0),
            study=_weighted_ratio_study("ratio>=1"),
        )
    )["hypotheses"][0]
    assert hypothesis["observed"] is None
    assert hypothesis["verdict"] == "inconclusive"
    for item in hypothesis["evidence"]:
        if item["label"] in {"on", "off"}:
            assert item["diff"] is None
            assert item["ci"] == [None, None]


def test_crucible_score_ratio_bootstraps_a_nondegenerate_weighted_interval(
    tmp_path: Path,
) -> None:
    a_q1, b_q1 = (1.0, 0.5, 1.0), (0.25, 0.5, 0.75)
    records = []
    for thinking in (False, True):
        for index, seed in enumerate((1, 2, 3)):
            records.extend(
                [
                    result(label="A", score=a_q1[index], suite="q1", seed=seed, thinking=thinking),
                    result(label="B", score=b_q1[index], suite="q1", seed=seed, thinking=thinking),
                    result(label="A", score=0.0, suite="q2", seed=seed, thinking=thinking),
                    result(label="B", score=1.0, suite="q2", seed=seed, thinking=thinking),
                ]
            )
    hypothesis = analyze_dataset(
        make_dataset(tmp_path, records=records, study=_weighted_ratio_study("ratio>=1.1"))
    )["hypotheses"][0]
    # Weighted A = (3 * 83.33 + 1 * 0) / 4 = 62.5; weighted B = (3 * 50 + 1 * 100) / 4 = 62.5.
    assert hypothesis["observed"] == pytest.approx(1.0)
    evidence = {item["label"]: item for item in hypothesis["evidence"]}
    for label in ("pooled", "on", "off"):
        lo, hi = evidence[label]["ci"]
        assert lo is not None and hi is not None
        assert lo < 1.0 < hi, (label, lo, hi)
        assert hi - lo > 0.1
    for mode in ("on", "off"):
        assert evidence[mode]["diff"] == pytest.approx(1.0)
    assert hypothesis["verdict"] == "inconclusive"


def test_bootstrap_ci_uses_the_pair_weighted_mean_with_unequal_repeats() -> None:
    # 20 tasks with nine +1 pairs each and 20 tasks with one -1 pair each: the pair mean is
    # (180 - 20) / 200 = 0.8, while a mean of task means would be 0.
    values: list[float] = []
    task_ids: list[str] = []
    for task in range(20):
        values += [1.0] * 9
        task_ids += [f"many-{task}"] * 9
        values.append(-1.0)
        task_ids.append(f"one-{task}")
    lo, hi = bootstrap_ci(values, task_ids=task_ids)
    assert lo <= 0.8 <= hi
    assert lo > 0.5
    # Equal repeats keep the previous estimator exactly (mean of means == pair mean).
    equal = bootstrap_ci([1.0, 1.0, 0.0, 0.0, 1.0, 0.0], task_ids=["a", "a", "b", "b", "c", "c"])
    assert equal[0] <= 0.5 <= equal[1]


def test_suite_comparison_ci_estimates_its_reported_pair_mean(tmp_path: Path) -> None:
    records = []
    for task in range(20):
        records += [result(label="A", score=1.0, seed=100 + task)] * 9
        records += [result(label="B", score=0.0, seed=100 + task)] * 9
        records += [result(label="A", score=0.0, seed=200 + task)]
        records += [result(label="B", score=1.0, seed=200 + task)]
    dataset = make_dataset(tmp_path, records=records)
    repeats: dict[tuple[str, str], int] = defaultdict(int)
    for record in dataset.records:
        key = (str(record["model_label"]), str(record["task_id"]))
        record["pairing_seed"] = f"repeat-{repeats[key]}"
        repeats[key] += 1
    summary = analyze_dataset(dataset)
    legacy = next(item for item in summary["comparisons"] if item["suite"] == "quality")
    assert legacy["diff"] == pytest.approx(0.8)
    assert legacy["ci"][0] <= 0.8 <= legacy["ci"][1]
    assert legacy["ci"][0] > 0
    mode_row = next(
        row
        for row in summary["comparison_summaries"]["off"][0]["rows"]
        if row["metric"] == "quality"
    )
    assert mode_row["diff"] == pytest.approx(80.0)
    assert mode_row["ci"][0] <= 80.0 <= mode_row["ci"][1]
    assert mode_row["ci"][0] > 0


def test_zero_weight_suites_are_excluded_from_overall_contrasts(tmp_path: Path) -> None:
    study = StudySpec.model_validate(
        {
            "name": "fixture",
            "title": "Fixture Study",
            "models": {"A": "model_a", "B": "model_b"},
            "thinking_modes": ["on", "off"],
            "suites": ["q1", "q2"],
            "seeds": {"public": [1], "private_env": None},
            "score_weights": {"q1": 1, "q2": 0},
            "comparisons": [{"id": "C1", "a": "A", "b": "B", "question": "compare"}],
            "hypotheses": [
                {
                    "id": "H1",
                    "text": "weighted",
                    "check": {"metric": "crucible_score", "compare": ["A", "B"], "expect": ">="},
                }
            ],
        }
    )
    records = [
        result(label="A", score=1.0, suite="q1", seed=1),
        result(label="B", score=0.0, suite="q1", seed=1),
        result(label="A", score=1.0, suite="q1", seed=2),
        result(label="B", score=0.5, suite="q1", seed=2),
        result(label="A", score=0.0, suite="q2", seed=3),
        result(label="B", score=1.0, suite="q2", seed=3),
    ]
    summary = analyze_dataset(make_dataset(tmp_path, records=records, study=study))
    rows = {row["metric"]: row for row in summary["comparison_summaries"]["off"][0]["rows"]}
    assert rows["crucible_score"]["n"] == 2
    assert rows["crucible_score"]["diff"] == pytest.approx(75.0)
    # The zero-weight suite keeps its own row.
    assert rows["q2"]["n"] == 1
    hypothesis = summary["hypotheses"][0]
    evidence = {item["label"]: item for item in hypothesis["evidence"]}
    assert evidence["pooled"]["n"] == 2
    assert evidence["off"]["n"] == 2
    assert hypothesis["observed"] == pytest.approx(75.0)


def test_named_suite_hypothesis_pairs_only_that_suite(tmp_path: Path) -> None:
    study = StudySpec.model_validate(
        {
            "name": "fixture",
            "title": "Fixture Study",
            "models": {"A": "model_a", "B": "model_b"},
            "thinking_modes": ["on", "off"],
            "suites": ["s1_coding", "reasoning"],
            "seeds": {"public": [1], "private_env": None},
            "score_weights": "default",
            "comparisons": [{"id": "C1", "a": "A", "b": "B", "question": "compare"}],
            "hypotheses": [
                {
                    "id": "H1",
                    "text": "coding ratio",
                    "check": {"metric": "s1_coding", "compare": ["A", "B"], "expect": "ratio>=1.5"},
                }
            ],
        }
    )
    records = [
        result(label="A", score=0.8, suite="s1_coding", seed=1),
        result(label="B", score=0.4, suite="s1_coding", seed=1),
        result(label="A", score=0.8, suite="s1_coding", seed=2),
        result(label="B", score=0.4, suite="s1_coding", seed=2),
        # A zero-denominator pair in another suite must not leak into the coding ratio.
        result(label="A", score=1.0, suite="reasoning", seed=3),
        result(label="B", score=0.0, suite="reasoning", seed=3),
    ]
    hypothesis = analyze_dataset(make_dataset(tmp_path, records=records, study=study))[
        "hypotheses"
    ][0]
    assert hypothesis["observed"] == pytest.approx(2.0)
    evidence = {item["label"]: item for item in hypothesis["evidence"]}
    assert evidence["pooled"]["n"] == 2
    assert evidence["off"]["diff"] == pytest.approx(2.0)
    assert evidence["off"]["n"] == 2
    assert hypothesis["values"] == {"a": pytest.approx(80.0), "b": pytest.approx(40.0)}


def test_named_suite_ratio_keeps_zero_denominator_pairs_within_that_suite(
    tmp_path: Path,
) -> None:
    study = StudySpec.model_validate(
        {
            "name": "fixture",
            "title": "Fixture Study",
            "models": {"A": "model_a", "B": "model_b"},
            "thinking_modes": ["on", "off"],
            "suites": ["s1_coding", "reasoning"],
            "seeds": {"public": [1], "private_env": None},
            "score_weights": "default",
            "comparisons": [{"id": "C1", "a": "A", "b": "B", "question": "compare"}],
            "hypotheses": [
                {
                    "id": "H1",
                    "text": "coding ratio",
                    "check": {"metric": "s1_coding", "compare": ["A", "B"], "expect": "ratio>=1"},
                }
            ],
        }
    )
    records = [
        result(label="A", score=0.8, suite="s1_coding", seed=1),
        result(label="B", score=0.8, suite="s1_coding", seed=1),
        result(label="A", score=0.4, suite="s1_coding", seed=2),
        result(label="B", score=0.0, suite="s1_coding", seed=2),
    ]
    hypothesis = analyze_dataset(make_dataset(tmp_path, records=records, study=study))[
        "hypotheses"
    ][0]
    # Ratio of sums within the suite: (80 + 40) / (80 + 0) = 1.5.
    assert hypothesis["observed"] == pytest.approx(1.5)


def test_mode_comparison_fairness_uses_that_modes_records(tmp_path: Path) -> None:
    v1 = {"engine": "e", "engine_version": "1", "backend_version": "b"}
    v2 = {"engine": "e", "engine_version": "2", "backend_version": "b"}
    records = []
    for thinking, env in ((False, v1), (True, v2)):
        for seed in (1, 2):
            records += [
                _timed(
                    result(
                        label="A", score=1.0, seed=seed, thinking=thinking, env=env, tok_per_s=20.0
                    )
                ),
                _timed(
                    result(
                        label="B", score=0.5, seed=seed, thinking=thinking, env=env, tok_per_s=10.0
                    )
                ),
            ]
    summary = analyze_dataset(make_dataset(tmp_path, records=records))
    by_scope = {
        scope: summary["comparison_summaries"][scope][0]["fairness"]
        for scope in ("all", "on", "off")
    }
    assert by_scope["off"]["comparable"] is True
    assert by_scope["on"]["comparable"] is True
    # Pooled across modes the engines differ, so the pooled check still withholds it.
    assert by_scope["all"]["comparable"] is False

    mixed = [
        _timed(result(label="A", score=1.0, seed=seed, env=v1, tok_per_s=20.0)) for seed in (1, 2)
    ] + [_timed(result(label="B", score=0.5, seed=seed, env=v2, tok_per_s=10.0)) for seed in (1, 2)]
    mixed_summary = analyze_dataset(make_dataset(tmp_path, records=mixed))
    assert mixed_summary["comparison_summaries"]["off"][0]["fairness"]["comparable"] is False


def _repeated_one_task(tmp_path: Path, pairs: list[tuple[float, float]], **kwargs: Any) -> Any:
    """Dataset with one task per model, repeated with distinct pairing seeds."""
    records = []
    for score_a, score_b in pairs:
        records += [result(label="A", score=score_a), result(label="B", score=score_b)]
    dataset = make_dataset(tmp_path, records=records, **kwargs)
    for index, record in enumerate(dataset.records):
        record["pairing_seed"] = f"repeat-{index // 2}"
    return dataset


def test_bootstrap_ci_needs_two_task_clusters() -> None:
    assert bootstrap_ci([1.0, 0.0, 1.0], task_ids=["t", "t", "t"]) == [None, None]
    lo, hi = bootstrap_ci([1.0, 0.0, 1.0, 0.0], task_ids=["t1", "t1", "t2", "t2"])
    assert lo is not None and hi is not None


def test_group_and_weighted_score_cis_need_two_task_clusters(tmp_path: Path) -> None:
    one = analyze_dataset(_repeated_one_task(tmp_path, [(1.0, 0.0), (0.0, 1.0), (1.0, 1.0)]))
    group = one["suite_stats"]["A|False|quality"]
    assert group["n"] == 3 and group["tasks"] == 1
    assert group["score"] == pytest.approx(200.0 / 3)
    assert group["ci"] == [None, None]
    assert one["modes_stats"]["all"]["A"]["suites"]["quality"]["ci"] == [None, None]
    weighted = one["modes_stats"]["off"]["A"]["crucible"]
    assert weighted["score"] == pytest.approx(200.0 / 3)
    assert weighted["n"] == 3
    assert weighted["ci"] == [None, None]
    leader = next(row for row in one["leaderboard"] if row["label"] == "A")
    assert leader["score"] == pytest.approx(200.0 / 3)
    assert leader["ci"] == [None, None]

    many = analyze_dataset(
        make_dataset(
            tmp_path,
            records=[
                result(label=label, score=score, seed=seed)
                for seed, (a_score, b_score) in enumerate(((1.0, 0.0), (0.0, 1.0), (1.0, 1.0)), 1)
                for label, score in (("A", a_score), ("B", b_score))
            ],
        )
    )
    assert many["suite_stats"]["A|False|quality"]["tasks"] == 3
    assert None not in many["suite_stats"]["A|False|quality"]["ci"]
    assert None not in many["modes_stats"]["off"]["A"]["crucible"]["ci"]
    assert None not in next(r for r in many["leaderboard"] if r["label"] == "A")["ci"]


def test_suite_rows_withhold_direction_with_one_task_cluster_despite_mcnemar(
    tmp_path: Path,
) -> None:
    # Ten discordant repeats of one task: a pair-level McNemar test would call it
    # significant (p ~ 0.002); the task-cluster test sees one cluster and gives p = 1.
    one = analyze_dataset(_repeated_one_task(tmp_path, [(1.0, 0.0)] * 10))
    legacy = next(item for item in one["comparisons"] if item["suite"] == "quality")
    assert legacy["n"] == 10
    assert legacy["diff"] == pytest.approx(1.0)
    assert legacy["discordant"] == {"a_pass_b_fail": 10, "a_fail_b_pass": 0}
    assert legacy["p"] == legacy["mcnemar_p"] == 1.0
    assert legacy["ci"] == [None, None]
    assert legacy["verdict"] == "insufficient_data"
    mode_row = next(
        row for row in one["comparison_summaries"]["off"][0]["rows"] if row["metric"] == "quality"
    )
    assert mode_row["n"] == 10
    assert mode_row["diff"] == pytest.approx(100.0)
    assert mode_row["p"] == 1.0
    assert mode_row["ci"] == [None, None]
    assert mode_row["verdict"] == "insufficient_data"

    # Ten distinct tasks with the same contrast: a normal directional verdict.
    many = analyze_dataset(
        make_dataset(
            tmp_path,
            records=[
                result(label=label, score=score, seed=seed)
                for seed in range(1, 11)
                for label, score in (("A", 1.0), ("B", 0.0))
            ],
        )
    )
    assert next(i for i in many["comparisons"] if i["suite"] == "quality")["verdict"] == "a_higher"
    many_row = next(
        r for r in many["comparison_summaries"]["off"][0]["rows"] if r["metric"] == "quality"
    )
    assert many_row["verdict"] == "a_higher"


def test_weighted_score_ci_with_one_task_in_each_suite_is_unavailable(tmp_path: Path) -> None:
    study = make_study(suites=["q1", "q2", "s6_efficiency"])
    records = [
        result(label="A", score=1.0, suite="q1"),
        result(label="A", score=0.0, suite="q2"),
        result(label="B", score=0.5, suite="q1"),
        result(label="B", score=0.5, suite="q2"),
    ]
    summary = analyze_dataset(make_dataset(tmp_path, records=records, study=study))
    # Two clusters, but the bootstrap resamples within each suite, so nothing varies.
    assert summary["modes_stats"]["off"]["A"]["crucible"]["ci"] == [None, None]
    overall = summary["comparison_summaries"]["off"][0]["rows"][0]
    assert overall["ci"] == [None, None]
    assert overall["verdict"] == "insufficient_data"


@pytest.mark.parametrize("metric", ["ttft_s", "peak_vram_gb"])
def test_hypotheses_on_metrics_without_a_value_mapping_fail_closed(
    tmp_path: Path, metric: str
) -> None:
    study = make_study(
        hypotheses=[
            {
                "id": "H9",
                "text": "unsupported metric",
                "check": {"metric": metric, "compare": ["A", "B"], "expect": "<="},
            }
        ]
    )
    records = [result(label=label, score=1.0, seed=seed) for seed in (1, 2) for label in ("A", "B")]
    with pytest.raises(AnalysisError, match=f"metric '{metric}' is not supported"):
        analyze_dataset(make_dataset(tmp_path, records=records, study=study))


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf, -5.0, 0.0])
def test_non_finite_or_non_positive_throughput_is_excluded_from_speed(
    tmp_path: Path, bad: float
) -> None:
    records = [
        result(label="A", score=1.0, seed=1, tok_per_s=40.0, ttft_s=0.1),
        result(label="A", score=1.0, seed=2, tok_per_s=bad, ttft_s=0.1),
        result(label="A", score=1.0, seed=3, tok_per_s=60.0, ttft_s=0.1),
        result(label="B", score=1.0, seed=1, tok_per_s=20.0, ttft_s=0.1),
        result(label="B", score=1.0, seed=2, tok_per_s=20.0, ttft_s=0.1),
        result(label="B", score=1.0, seed=3, tok_per_s=20.0, ttft_s=0.1),
    ]
    for record in records:
        record.latency_s = 2.0
    summary = analyze_dataset(make_dataset(tmp_path, records=records))
    # The bad record is dropped; the usable speeds still give a finite mean.
    assert summary["efficiency"]["A"]["gen_tok_per_s"] == pytest.approx(50.0)
    assert summary["modes_stats"]["off"]["A"]["efficiency"]["gen_tok_per_s"] == pytest.approx(50.0)
    # The persisted summary is strict JSON: no NaN or Infinity tokens.
    json.dumps(summary, allow_nan=False)
    json.loads(
        (tmp_path / "results/fixture/analysis/summary.json").read_text(encoding="utf-8"),
        parse_constant=lambda token: pytest.fail(f"non-JSON token {token}"),
    )


def _ratio_study(metric: str, expect: str) -> StudySpec:
    return make_study(
        hypotheses=[
            {
                "id": "H1",
                "text": "ratio",
                "check": {"metric": metric, "compare": ["A", "B"], "expect": expect},
            }
        ]
    )


@pytest.mark.parametrize("metric", ["crucible_score", "quality"])
def test_ratio_with_undefined_bootstrap_draws_has_no_ci_and_stays_inconclusive(
    tmp_path: Path, metric: str
) -> None:
    # Two matched tasks: A = [1, 1], B = [0, 1]. The ratio is 2. About a quarter of the
    # draws pick B's zero task twice, where the ratio is undefined; dropping them would
    # remove exactly the upper tail and wrongly reject ratio >= 3.
    records = [
        result(label="A", score=1.0, seed=1),
        result(label="B", score=0.0, seed=1),
        result(label="A", score=1.0, seed=2),
        result(label="B", score=1.0, seed=2),
    ]
    hypothesis = analyze_dataset(
        make_dataset(tmp_path, records=records, study=_ratio_study(metric, "ratio>=3"))
    )["hypotheses"][0]
    assert hypothesis["observed"] == pytest.approx(2.0)  # zero-score pairs kept
    assert hypothesis["ci"] == [None, None]
    assert hypothesis["verdict"] == "inconclusive"
    assert re.fullmatch(
        r"no confidence interval: the ratio denominator was not positive in \d+ of 10000 "
        r"bootstrap draws",
        hypothesis["reason"],
    )
    undefined = int(hypothesis["reason"].split(" in ")[1].split(" of ")[0])
    assert 2000 < undefined < 3000
    off = next(item for item in hypothesis["evidence"] if item["label"] == "off")
    assert off["diff"] == pytest.approx(2.0) and off["ci"] == [None, None]


@pytest.mark.parametrize("metric", ["crucible_score", "quality"])
def test_ratio_without_undefined_draws_keeps_its_interval(tmp_path: Path, metric: str) -> None:
    records = [
        result(label="A", score=1.0, seed=1),
        result(label="B", score=0.5, seed=1),
        result(label="A", score=1.0, seed=2),
        result(label="B", score=1.0, seed=2),
    ]
    hypothesis = analyze_dataset(
        make_dataset(tmp_path, records=records, study=_ratio_study(metric, "ratio>=3"))
    )["hypotheses"][0]
    assert hypothesis["observed"] == pytest.approx(2.0 / 1.5)
    assert None not in hypothesis["ci"]
    assert hypothesis["verdict"] == "rejected"


@pytest.mark.parametrize(
    ("latency", "ttft", "eligible"),
    [
        (0.150000, 0.100000, True),  # exactly 50 ms; the float difference is 0.049999...
        (0.350000, 0.300000, True),  # exactly 50 ms
        (0.149999, 0.100000, False),  # 49,999 microseconds
        (0.150001, 0.100000, True),
    ],
)
def test_decode_window_boundary_counts_recorded_microseconds(
    latency: float, ttft: float, eligible: bool
) -> None:
    from analysis.stats import _is_valid_speed_row

    assert 0.150000 - 0.100000 < 0.05  # the float error that the microsecond rule avoids
    row = {"error": None, "tok_per_s": 100.0, "latency_s": latency, "ttft_s": ttft}
    row["timing_recorded"] = True
    assert _is_valid_speed_row(row) is eligible


def test_measured_zero_length_decode_window_is_excluded_but_legacy_rows_stay() -> None:
    from analysis.load import _safe_record
    from analysis.stats import _is_valid_speed_row

    base = result(label="A", score=1.0, tok_per_s=500.0).model_dump(mode="json")
    legacy = {k: v for k, v in base.items() if k not in {"latency_s", "ttft_s"}}
    zero = {**legacy, "latency_s": 0.0, "ttft_s": 0.0}
    burst = {**legacy, "latency_s": 0.3, "ttft_s": 0.298}
    good = {**legacy, "latency_s": 2.0, "ttft_s": 0.1}
    rows = {
        name: _safe_record(Result.model_validate(raw))
        for name, raw in (("legacy", legacy), ("zero", zero), ("burst", burst), ("good", good))
    }
    assert rows["legacy"]["timing_recorded"] is False
    assert all(rows[name]["timing_recorded"] for name in ("zero", "burst", "good"))
    # A measured zero (or 2 ms) window inflates throughput: excluded. No timing: eligible.
    assert {name: _is_valid_speed_row(row) for name, row in rows.items()} == {
        "legacy": True,
        "zero": False,
        "burst": False,
        "good": True,
    }


def _timed(record: Result, *, latency: float = 2.0, ttft: float = 0.1) -> Result:
    return record.model_copy(update={"latency_s": latency, "ttft_s": ttft})


def test_builtin_speed_metric_wins_over_a_suite_of_the_same_name(tmp_path: Path) -> None:
    study = make_study(
        suites=["gen_tok_per_s", "quality", "s6_efficiency"],
        hypotheses=[
            {
                "id": "H1",
                "text": "speed",
                "check": {"metric": "gen_tok_per_s", "compare": ["A", "B"], "expect": "ratio>=1"},
            }
        ],
    )
    records = []
    for seed in (1, 2):
        records += [
            _timed(result(label="A", score=1.0, seed=seed, suite="gen_tok_per_s", tok_per_s=20.0)),
            _timed(result(label="B", score=1.0, seed=seed, suite="gen_tok_per_s", tok_per_s=10.0)),
            _timed(result(label="A", score=1.0, seed=seed, suite="quality", tok_per_s=10.0)),
            _timed(result(label="B", score=1.0, seed=seed, suite="quality", tok_per_s=30.0)),
        ]
    hypothesis = analyze_dataset(make_dataset(tmp_path, records=records, study=study))[
        "hypotheses"
    ][0]
    # All speed rows: (2*20 + 2*10) / (2*10 + 2*30) = 0.75, not the suite-only 2.0.
    assert hypothesis["observed"] == pytest.approx(0.75)


def test_mode_speed_fairness_uses_only_speed_eligible_rows(tmp_path: Path) -> None:
    v1 = {"engine": "e", "engine_version": "1", "backend_version": "b"}
    v2 = {"engine": "e", "engine_version": "2", "backend_version": "b"}
    records = [
        _timed(result(label=label, score=1.0, seed=seed, tok_per_s=speed, env=v1))
        for seed in (1, 2)
        for label, speed in (("A", 40.0), ("B", 20.0))
    ]
    # A timeout on another engine: excluded from the speed means, so it must not
    # withhold the comparison.
    records.append(
        _timed(result(label="A", score=0.0, seed=3, error="timeout", tok_per_s=0.0, env=v2))
    )
    records.append(_timed(result(label="B", score=1.0, seed=3, tok_per_s=20.0, env=v1)))
    summary = analyze_dataset(make_dataset(tmp_path, records=records))
    off = summary["comparison_summaries"]["off"][0]
    assert off["fairness"]["comparable"] is True
    # Without any speed-eligible row there is nothing to check, and the reason says so.
    no_speed = [result(label=label, score=1.0, seed=seed) for seed in (1, 2) for label in "AB"]
    fairness = analyze_dataset(make_dataset(tmp_path, records=no_speed))["comparison_summaries"][
        "off"
    ][0]["fairness"]
    assert fairness == {
        "comparable": False,
        "reason": "no speed-eligible records for both models",
    }
    assert summary["comparison_summaries"]["all"][0]["fairness"]["comparable"] is True
    # A contributing row on another engine still withholds it.
    records.append(_timed(result(label="A", score=1.0, seed=4, tok_per_s=40.0, env=v2)))
    records.append(_timed(result(label="B", score=1.0, seed=4, tok_per_s=20.0, env=v1)))
    summary = analyze_dataset(make_dataset(tmp_path, records=records))
    assert summary["comparison_summaries"]["off"][0]["fairness"]["comparable"] is False


def test_difference_bootstrap_clusters_by_suite_and_task(tmp_path: Path) -> None:
    study = make_study(
        suites=["q1", "q2", "s6_efficiency"],
        hypotheses=[
            {
                "id": "H1",
                "text": "speed difference",
                "check": {"metric": "gen_tok_per_s", "compare": ["A", "B"], "expect": ">=0"},
            }
        ],
    )
    records = []
    for suite, delta in (("q1", 10.0), ("q2", 12.0)):
        for label, speed in (("A", 30.0 + delta), ("B", 30.0)):
            records.append(
                _timed(
                    result(label=label, score=1.0, suite=suite, tok_per_s=speed).model_copy(
                        update={"task_id": "shared"}
                    )
                )
            )
    hypothesis = analyze_dataset(make_dataset(tmp_path, records=records, study=study))[
        "hypotheses"
    ][0]
    # Two suite-task clusters share the task id "shared": they are still two clusters.
    assert hypothesis["observed"] == pytest.approx(11.0)
    assert None not in hypothesis["ci"]
    off = next(item for item in hypothesis["evidence"] if item["label"] == "off")
    assert None not in off["ci"]


@pytest.mark.parametrize(
    ("bucket", "accepted"),
    [
        (4096, True),
        ("4096", True),
        (4096.0, True),
        (4096.5, False),
        ("4096.5", False),
        (True, False),
    ],
)
def test_context_length_buckets_must_be_integers(
    tmp_path: Path, bucket: Any, accepted: bool
) -> None:
    study = make_study(suites=["s3_longctx", "s6_efficiency"])
    records = [
        result(label=label, score=1.0, suite="s3_longctx").model_copy(
            update={"meta": {"bucket": bucket}}
        )
        for label in ("A", "B")
    ]
    summary = analyze_dataset(make_dataset(tmp_path, records=records, study=study))
    lengths = {point["length"] for point in summary["long_context"]}
    warned = [w for w in summary["warnings"] if w["code"] == "invalid_context_length"]
    if accepted:
        assert lengths == {4096} and not warned
    else:
        assert lengths == set() and len(warned) == 2


def _exact_mcnemar(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    return float(min(1.0, 2.0 * sum(math.comb(n, k) for k in range(min(b, c) + 1)) / 2**n))


@pytest.mark.parametrize("b,c", [(0, 0), (1, 0), (3, 3), (5, 1), (0, 9), (12, 4), (30, 17)])
def test_cluster_test_with_one_pair_per_task_is_the_exact_mcnemar_test(b: int, c: int) -> None:
    nets = {f"t{i}": 1 for i in range(b)} | {f"u{i}": -1 for i in range(c)}
    assert _cluster_mcnemar_p(nets) == pytest.approx(_exact_mcnemar(b, c), rel=1e-12)
    # Concordant clusters (net 0) carry no sign information and do not change p.
    assert _cluster_mcnemar_p({**nets, "x": 0, "y": 0}) == _cluster_mcnemar_p(nets)


def test_cluster_test_enumerates_the_exact_sign_flip_distribution() -> None:
    # Nets 3, 1, -1 (observed sum 3): the 8 sign flips of |3|, |1|, |1| give sums
    # +-5, +-3, +-3, +-1, so 6 of 8 reach |3|.
    assert _cluster_mcnemar_p({"a": 3, "b": 1, "c": -1}) == pytest.approx(0.75)
    # Nets 2, 2, 2, 1 (sum 7): only the all-positive and all-negative flips reach |7|.
    assert _cluster_mcnemar_p({"a": 2, "b": 2, "c": 2, "d": 1}) == pytest.approx(2 / 16)
    # Opposite discordances inside one task cancel: that task is not evidence.
    assert _cluster_mcnemar_p({"a": 0, "b": 2}) == 1.0
    # Deterministic and order-independent.
    nets = {f"t{i}": (i % 4) - 1 for i in range(40)}
    assert _cluster_mcnemar_p(nets) == _cluster_mcnemar_p(dict(reversed(nets.items())))


def _repeated_tasks(
    tmp_path: Path, tasks: int, seeds: int, modes: tuple[bool, ...] = (False,)
) -> Any:
    """A beats B on every pair; each task repeats across ``seeds`` seeds and ``modes``."""
    records = [
        result(label=label, score=score, seed=seed, thinking=thinking)
        for task in range(tasks)
        for seed in range(1, seeds + 1)
        for thinking in modes
        for label, score in (("A", 1.0), ("B", 0.0))
    ]
    dataset = make_dataset(tmp_path, records=records)
    for index, record in enumerate(dataset.records):
        task = index // (2 * seeds * len(modes))
        record["task_id"] = f"task-{task}"
        record["pairing_seed"] = str(record["output_ref"])
    return dataset


def test_repeated_seeds_of_a_task_are_one_unit_in_suite_significance(tmp_path: Path) -> None:
    # Four tasks x three seeds: twelve discordant pairs (pair-level McNemar p ~ 0.0005)
    # but only four independent task clusters (p = 2/16 = 0.125): no directional verdict.
    dataset = _repeated_tasks(tmp_path, tasks=4, seeds=3)
    _, discordant, _, nets = _paired_with_clusters(
        [r for r in dataset.records if r["model_label"] == "A"],
        [r for r in dataset.records if r["model_label"] == "B"],
    )
    assert discordant == {"a_pass_b_fail": 12, "a_fail_b_pass": 0}
    assert sorted(nets.values()) == [3, 3, 3, 3]
    assert _exact_mcnemar(12, 0) < 0.001
    summary = analyze_dataset(dataset)
    legacy = next(item for item in summary["comparisons"] if item["suite"] == "quality")
    assert legacy["n"] == 12 and legacy["diff"] == pytest.approx(1.0)
    assert legacy["p"] == pytest.approx(0.125)
    assert legacy["ci"][0] is not None and legacy["ci"][0] > 0  # CI alone excludes 0
    assert legacy["verdict"] == "no_significant_difference"
    for family in ("off", "all"):
        row = next(
            r
            for r in summary["comparison_summaries"][family][0]["rows"]
            if r["metric"] == "quality"
        )
        assert row["n"] == 12 and row["diff"] == pytest.approx(100.0)
        assert row["p"] == pytest.approx(0.125)
        assert row["verdict"] == "no_significant_difference"

    # Enough independent tasks still give a directional verdict (2/2^6 = 0.03125).
    six = analyze_dataset(_repeated_tasks(tmp_path, tasks=6, seeds=3))
    six_row = next(i for i in six["comparisons"] if i["suite"] == "quality")
    assert six_row["p"] == pytest.approx(2 / 2**6)
    assert six_row["verdict"] == "a_higher"


def test_pooled_modes_of_a_task_share_one_cluster(tmp_path: Path) -> None:
    summary = analyze_dataset(_repeated_tasks(tmp_path, tasks=5, seeds=2, modes=(False, True)))
    pooled = next(
        r for r in summary["comparison_summaries"]["all"][0]["rows"] if r["metric"] == "quality"
    )
    on = next(
        r for r in summary["comparison_summaries"]["on"][0]["rows"] if r["metric"] == "quality"
    )
    assert pooled["n"] == 20 and on["n"] == 10
    # Five task clusters in each view, whatever the number of pooled pairs.
    assert pooled["p"] == on["p"] == pytest.approx(2 / 2**5)


def test_mixed_discordance_and_partial_scores_within_repeated_tasks(tmp_path: Path) -> None:
    # Task t0: three seeds A>B, one seed B>A (net 2). Task t1: partial credit only
    # (0.5 vs 0.0 is a fail/fail pair, not discordant; net 0). Task t2: A>B once (net 1).
    plan = {
        "t0": [(1.0, 0.0), (1.0, 0.0), (1.0, 0.0), (0.0, 1.0)],
        "t1": [(0.5, 0.0), (0.5, 0.0)],
        "t2": [(1.0, 0.0)],
    }
    records = []
    keys = []
    for task, pairs in plan.items():
        for repeat, (score_a, score_b) in enumerate(pairs):
            records += [result(label="A", score=score_a), result(label="B", score=score_b)]
            keys += [(task, repeat), (task, repeat)]
    dataset = make_dataset(tmp_path, records=records)
    for record, (task, repeat) in zip(dataset.records, keys, strict=True):
        record["task_id"] = task
        record["pairing_seed"] = f"repeat-{repeat}"
    rows_a = [r for r in dataset.records if r["model_label"] == "A"]
    rows_b = [r for r in dataset.records if r["model_label"] == "B"]
    diffs, discordant, _, nets = _paired_with_clusters(rows_a, rows_b)
    assert discordant == {"a_pass_b_fail": 4, "a_fail_b_pass": 1}
    assert {key.split("\x00")[1]: value for key, value in nets.items()} == {"t0": 2, "t2": 1}
    # The difference keeps the partial scores (they are not rounded to pass/fail).
    assert sum(diffs) / len(diffs) == pytest.approx((3 - 1 + 0.5 + 0.5 + 1) / 7)
    # Sign flips of |2|, |1|: sums +-3, +-1; observed 3 is reached by 2 of 4.
    summary = analyze_dataset(dataset)
    legacy = next(item for item in summary["comparisons"] if item["suite"] == "quality")
    assert legacy["p"] == pytest.approx(0.5)
    assert _exact_mcnemar(4, 1) == pytest.approx(0.375)  # pair-level would claim more


@pytest.mark.parametrize("copies", [2, 5, 20])
def test_uniform_whole_design_duplication_leaves_suite_p_values_unchanged(
    tmp_path: Path, copies: int
) -> None:
    # Every task's outcomes repeated the same number of times (uniform whole-design
    # replication) scale every cluster net alike: legacy and all/on/off p are unchanged.
    # Selective repetition is a different case; see the next test.
    base = analyze_dataset(_repeated_tasks(tmp_path, tasks=4, seeds=1, modes=(False, True)))
    more = analyze_dataset(_repeated_tasks(tmp_path, tasks=4, seeds=copies, modes=(False, True)))
    assert len(_suite_ps(base)) == 4
    assert _suite_ps(more) == _suite_ps(base)
    assert all(p == pytest.approx(0.125) for p in _suite_ps(more))


def _suite_ps(summary: dict[str, Any], suite: str = "quality") -> list[float]:
    ps = [i["p"] for i in summary["comparisons"] if i["suite"] == suite]
    for family in ("all", "on", "off"):
        ps += [
            r["p"]
            for r in summary["comparison_summaries"].get(family, [{"rows": []}])[0]["rows"]
            if r["metric"] == suite
        ]
    return ps


@pytest.mark.parametrize("factor", [2, 3, 10])
def test_heterogeneous_nets_scale_uniformly_but_selective_repeats_reweight(factor: int) -> None:
    mixed = {"a": 3, "b": 1, "c": -1, "d": 0, "e": -2, "f": 2}
    scaled = {key: factor * value for key, value in mixed.items()}
    assert _cluster_mcnemar_p(scaled) == _cluster_mcnemar_p(mixed)
    # Selective repetition of one task re-weights it (pair-weighted contrast): p can move,
    # here down, without any new task. This is the documented behaviour, not invariance.
    base = {"a": -1, "b": -1, "c": -1, "d": 1}
    assert _cluster_mcnemar_p(base) == pytest.approx(0.625)
    assert _cluster_mcnemar_p({**base, "a": -10}) == pytest.approx(0.5)


def _mixed_dataset(
    tmp_path: Path, plan: dict[tuple[str, str, bool], list[tuple[float, float]]], **kwargs: Any
) -> Any:
    """``plan[(suite, task, thinking)]`` = per-repeat (A score, B score)."""
    records = []
    keys = []
    for (suite, task, thinking), pairs in plan.items():
        for repeat, (score_a, score_b) in enumerate(pairs):
            for label, score in (("A", score_a), ("B", score_b)):
                records.append(result(label=label, score=score, suite=suite, thinking=thinking))
                keys.append((task, repeat))
    dataset = make_dataset(tmp_path, records=records, **kwargs)
    for record, (task, repeat) in zip(dataset.records, keys, strict=True):
        record["task_id"] = task
        record["pairing_seed"] = f"repeat-{repeat}"
    return dataset


_MIXED_PLAN: dict[tuple[str, str, bool], list[tuple[float, float]]] = {
    # Mixed magnitudes and signs, partial credit, and a task whose modes cancel.
    ("quality", "t0", False): [(1.0, 0.0), (1.0, 0.0), (1.0, 0.0)],
    ("quality", "t0", True): [(1.0, 0.0)],
    ("quality", "t1", False): [(0.0, 1.0), (1.0, 0.0)],
    ("quality", "t2", False): [(1.0, 0.0), (0.5, 0.0)],
    ("quality", "t2", True): [(0.0, 1.0)],
    ("quality", "t3", False): [(1.0, 0.0)],
    ("quality", "t3", True): [(0.0, 1.0)],
    ("quality", "t4", True): [(1.0, 0.0), (1.0, 0.0)],
    ("quality", "t5", False): [(0.0, 1.0)],
}


def test_mode_cancellation_and_mixed_nets_in_every_view(tmp_path: Path) -> None:
    summary = analyze_dataset(_mixed_dataset(tmp_path, _MIXED_PLAN))
    # Cluster nets by view (t3 cancels when modes are pooled; t1 cancels within off):
    off = {"t0": 3, "t1": 0, "t2": 1, "t3": 1, "t5": -1}
    on = {"t0": 1, "t2": -1, "t3": -1, "t4": 2}
    pooled = {"t0": 4, "t1": 0, "t2": 0, "t3": 0, "t4": 2, "t5": -1}
    expected = {
        "off": _cluster_mcnemar_p(off),
        "on": _cluster_mcnemar_p(on),
        "all": _cluster_mcnemar_p(pooled),
    }
    # Hand check of the pooled view: nets 4, 2, -1 (sum 5): flips reaching |5| are
    # (+4+2-1), (+4+2+1) and their negatives, 4 of 8.
    assert expected["all"] == pytest.approx(0.5)
    legacy = next(i for i in summary["comparisons"] if i["suite"] == "quality")
    assert legacy["p"] == pytest.approx(expected["all"])
    assert legacy["discordant"] == {"a_pass_b_fail": 9, "a_fail_b_pass": 4}  # net 5 = 4+2-1
    for family, value in expected.items():
        row = next(
            r
            for r in summary["comparison_summaries"][family][0]["rows"]
            if r["metric"] == "quality"
        )
        assert row["p"] == pytest.approx(value), family


def test_swapping_models_and_permuting_tasks_keep_p_and_mirror_verdicts(tmp_path: Path) -> None:
    dataset = _mixed_dataset(tmp_path, _MIXED_PLAN)
    base = analyze_dataset(dataset)
    swapped_records = []
    for record in dataset.records:
        row = dict(record)
        row["model_label"] = {"A": "B", "B": "A"}[row["model_label"]]
        row["model_id"] = {"model_a": "model_b", "model_b": "model_a"}[row["model_id"]]
        swapped_records.append(row)
    swapped = analyze_dataset(
        dataclasses.replace(dataset, records=tuple(swapped_records), analysis_dir=tmp_path / "s")
    )
    assert _suite_ps(swapped) == pytest.approx(_suite_ps(base))
    for left, right in zip(base["comparisons"], swapped["comparisons"], strict=True):
        assert right["diff"] == pytest.approx(-left["diff"]) if left["diff"] is not None else True
        assert right["verdict"] == {
            "a_higher": "b_higher",
            "b_higher": "a_higher",
        }.get(left["verdict"], left["verdict"])
    # Task and record order do not matter.
    reordered = analyze_dataset(
        dataclasses.replace(
            dataset, records=tuple(reversed(dataset.records)), analysis_dir=tmp_path / "r"
        )
    )
    assert _suite_ps(reordered) == _suite_ps(base)
    assert [i["p_holm"] for i in reordered["comparisons"]] == [
        i["p_holm"] for i in base["comparisons"]
    ]
    # A fixture with a directional result: six independent tasks all favoring A.
    aligned_plan = {("quality", f"t{task}", False): [(1.0, 0.0), (1.0, 0.0)] for task in range(6)}
    aligned = _mixed_dataset(tmp_path / "aligned", aligned_plan)
    _assert_swap_mirrors(tmp_path / "aligned-swap", aligned, "a_higher")


def _swap(dataset: Any, analysis_dir: Path) -> Any:
    records = []
    for record in dataset.records:
        row = dict(record)
        row["model_label"] = {"A": "B", "B": "A"}[row["model_label"]]
        row["model_id"] = {"model_a": "model_b", "model_b": "model_a"}[row["model_id"]]
        records.append(row)
    return dataclasses.replace(dataset, records=tuple(records), analysis_dir=analysis_dir)


def _quality_rows(summary: dict[str, Any]) -> list[dict[str, Any]]:
    rows = [i for i in summary["comparisons"] if i["suite"] == "quality"]
    for family in summary["comparison_summaries"].values():
        rows.extend(r for r in family[0]["rows"] if r["metric"] == "quality")
    return rows


def _assert_swap_mirrors(swap_dir: Path, dataset: Any, verdict: str) -> None:
    before = _quality_rows(analyze_dataset(dataset))
    after = _quality_rows(analyze_dataset(_swap(dataset, swap_dir)))
    mirrored = {"a_higher": "b_higher", "b_higher": "a_higher"}.get(verdict, verdict)
    assert [r["verdict"] for r in before] == [verdict] * len(before)
    assert [r["verdict"] for r in after] == [mirrored] * len(after)
    assert [r["p_holm"] for r in after] == pytest.approx([r["p_holm"] for r in before])


# Eight tasks x three seeds: A wins the exact pass on one seed (1 vs 0) and loses it on
# two (0.9 vs 1). Mean score favors A (+0.2667), exact-pass net discordance favors B (-8).
_CONFLICT_PLAN = {
    ("quality", f"t{task}", False): [(1.0, 0.0), (0.9, 1.0), (0.9, 1.0)] for task in range(8)
}
_AGREE_PLAN = {
    ("quality", f"t{task}", False): [(1.0, 0.0), (1.0, 0.0), (0.9, 1.0)] for task in range(8)
}


def test_directional_verdict_needs_score_and_exact_pass_to_agree() -> None:
    assert _directional_verdict(0.3, 4) == ("a_higher", None)
    assert _directional_verdict(-0.3, -4) == ("b_higher", None)
    assert _directional_verdict(0.3, -4) == ("no_significant_difference", DIRECTION_CONFLICT_REASON)
    assert _directional_verdict(-0.3, 4) == ("no_significant_difference", DIRECTION_CONFLICT_REASON)
    # Zero net discordance is not directional evidence.
    assert _directional_verdict(0.3, 0) == ("no_significant_difference", DIRECTION_CONFLICT_REASON)


def test_opposite_score_and_exact_pass_directions_withhold_the_winner(tmp_path: Path) -> None:
    summary = analyze_dataset(_mixed_dataset(tmp_path, _CONFLICT_PLAN))
    rows = _quality_rows(summary)
    assert len(rows) == 3  # legacy, all, off
    legacy = rows[0]
    assert legacy["diff"] == pytest.approx(0.8 / 3)
    assert legacy["ci"][0] > 0  # the mean-score CI excludes 0 in A's favor
    assert legacy["p"] == pytest.approx(2 / 2**8)  # the exact-pass test favors B
    assert legacy["discordant"] == {"a_pass_b_fail": 8, "a_fail_b_pass": 16}
    for row in rows:
        assert row["p_holm"] < 0.05
        assert row["verdict"] == "no_significant_difference"
        assert row["reason"] == DIRECTION_CONFLICT_REASON
    # Both orientations: swapping the models withholds the direction too.
    swapped = _quality_rows(
        analyze_dataset(_swap(_mixed_dataset(tmp_path / "c", _CONFLICT_PLAN), tmp_path / "cs"))
    )
    assert [r["verdict"] for r in swapped] == ["no_significant_difference"] * 3
    assert all(r["reason"] == DIRECTION_CONFLICT_REASON for r in swapped)


def test_agreeing_score_and_exact_pass_directions_keep_the_winner(tmp_path: Path) -> None:
    rows = _quality_rows(analyze_dataset(_mixed_dataset(tmp_path, _AGREE_PLAN)))
    assert rows[0]["p"] == pytest.approx(2 / 2**8)
    assert all("reason" not in r for r in rows)
    _assert_swap_mirrors(tmp_path / "swap", _mixed_dataset(tmp_path / "a", _AGREE_PLAN), "a_higher")


def _holm_reference(p_values: list[float]) -> list[float]:
    order = sorted(range(len(p_values)), key=lambda i: p_values[i])
    adjusted = [0.0] * len(p_values)
    running = 0.0
    for rank, index in enumerate(order):
        running = max(running, min(1.0, (len(p_values) - rank) * p_values[index]))
        adjusted[index] = running
    return adjusted


def test_holm_family_uses_cluster_p_values_and_gates_verdicts(tmp_path: Path) -> None:
    # Two suites in one family: "strong" has six independent A>B tasks (p = 2/64), and
    # "weak" has the same twelve pairs concentrated in two tasks (p = 2/4 = 0.5). A
    # pair-level test would rate both alike (12 vs 0 discordant pairs).
    plan: dict[tuple[str, str, bool], list[tuple[float, float]]] = {}
    for task in range(6):
        plan[("strong", f"s{task}", False)] = [(1.0, 0.0), (1.0, 0.0)]
    for task in range(2):
        plan[("weak", f"w{task}", False)] = [(1.0, 0.0)] * 6
    summary = analyze_dataset(
        _mixed_dataset(tmp_path, plan, study=make_study(suites=["strong", "weak"]))
    )
    rows = {i["suite"]: i for i in summary["comparisons"]}
    assert rows["strong"]["discordant"] == rows["weak"]["discordant"]
    assert rows["strong"]["p"] == pytest.approx(2 / 64)
    assert rows["weak"]["p"] == pytest.approx(0.5)
    holm = _holm_reference([rows["strong"]["p"], rows["weak"]["p"]])
    assert rows["strong"]["p_holm"] == pytest.approx(holm[0]) == pytest.approx(4 / 64)
    assert rows["weak"]["p_holm"] == pytest.approx(holm[1])
    # strong: CI excludes 0 but Holm p = 0.0625 >= 0.05 -> no directional verdict.
    assert rows["strong"]["ci"][0] is not None and rows["strong"]["ci"][0] > 0
    assert rows["strong"]["verdict"] == "no_significant_difference"
    assert rows["weak"]["verdict"] == "no_significant_difference"
    mode_rows = {
        r["metric"]: r
        for r in summary["comparison_summaries"]["off"][0]["rows"]
        if r["metric"] != "crucible_score"
    }
    assert mode_rows["strong"]["p_holm"] == pytest.approx(4 / 64)
    assert mode_rows["weak"]["p_holm"] == pytest.approx(0.5)
    # The mode verdict uses the adjusted p (raw 2/64 < 0.05 would have named a winner).
    assert mode_rows["strong"]["ci"][0] > 0
    assert mode_rows["strong"]["verdict"] == "no_significant_difference"
    assert mode_rows["weak"]["verdict"] == "no_significant_difference"


# --- PR8 correction C05: scaled-timing overflow and non-finite TTFT means ---

REPO_ROOT = Path(__file__).resolve().parents[2]


def _strict_json(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        path.read_text(encoding="utf-8"),
        parse_constant=lambda token: pytest.fail(f"non-JSON token {token}"),
    )
    return data


@pytest.mark.parametrize(
    "bad",
    [
        ("ttft_s", "Infinity"),
        ("ttft_s", "-Infinity"),
        ("latency_s", "Infinity"),
        ("latency_s", "1e308"),  # finite, but overflows when scaled to microseconds
        ("ttft_s", "1e308"),
    ],
)
def test_raw_timings_that_overflow_are_excluded_and_the_summary_stays_strict_json(
    tmp_path: Path, bad: tuple[str, str]
) -> None:
    """C05 loader-to-summary oracle: a raw record whose timing is non-finite or overflows
    when scaled is accepted by the loader, excluded from speed/TTFT means, and the persisted
    summary.json is strict JSON. Same means as with the bad record absent."""
    import shutil

    from crucible.service import ServiceContext
    from crucible.service.analysis import get_analysis

    from .conftest import write_jsonl

    def root_with(lines_bad: bool, root: Path) -> dict[str, Any]:
        shutil.copytree(REPO_ROOT / "models", root / "models")
        shutil.copytree(REPO_ROOT / "studies", root / "studies")
        records = [
            result(label=label, score=1.0, seed=seed, tok_per_s=tps, ttft_s=ttft).model_copy(
                update={"study": "_ci_smoke", "latency_s": 2.0}
            )
            for label, seed, tps, ttft in (
                ("A", 1, 40.0, 0.25),
                ("A", 2, 50.0, 0.5),
                ("A", 3, 60.0, 0.75),
                ("B", 1, 20.0, 0.5),
                ("B", 2, 20.0, 0.5),
                ("B", 3, 20.0, 0.5),
            )
        ]
        path = root / "results/_ci_smoke/raw/run1/results.jsonl"
        write_jsonl(path, records)
        lines = path.read_text(encoding="utf-8").splitlines()
        field, token = bad
        if lines_bad:
            # One extra A record with the bad timing, written as raw JSON text.
            extra = json.loads(lines[1])
            extra["task_id"] = "task-9-False-quality"
            extra["seed"] = 9
            extra["tok_per_s"] = 999.0
            text = json.dumps(extra)
            text = re.sub(rf'"{field}": [^,}}]+', f'"{field}": {token}', text)
            lines.append(text)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        summary = get_analysis(ServiceContext(root_dir=root), "_ci_smoke", run_id="run1")
        persisted = _strict_json(root / "results/_ci_smoke/analysis/summary.json")
        assert persisted["inputs_fingerprint"] == summary["inputs_fingerprint"]
        return persisted

    clean = root_with(False, tmp_path / "clean")
    dirty = root_with(True, tmp_path / "dirty")
    for key in ("gen_tok_per_s", "ttft_s"):
        assert math.isfinite(dirty["efficiency"]["A"][key])
    # The bad record never enters the speed mean (its scaled window is not finite).
    assert dirty["efficiency"]["A"]["gen_tok_per_s"] == pytest.approx(
        clean["efficiency"]["A"]["gen_tok_per_s"]
    )
    if bad != ("ttft_s", "1e308"):
        # A non-finite TTFT is excluded; a finite one (latency cases: 0.5) enters as before.
        assert dirty["efficiency"]["A"]["ttft_s"] == pytest.approx(
            clean["efficiency"]["A"]["ttft_s"]
        )
    assert dirty["total_results"] == clean["total_results"] + 1


def test_raw_integer_timing_too_large_for_a_float_refuses_the_analysis(tmp_path: Path) -> None:
    """An integer literal beyond float range is an invalid record: the analysis is refused
    (fail closed) and no summary is written; it never reaches a mean."""
    import shutil

    from crucible.service import ServiceContext, ServiceError
    from crucible.service.analysis import get_analysis

    from .conftest import write_jsonl

    shutil.copytree(REPO_ROOT / "models", tmp_path / "models")
    shutil.copytree(REPO_ROOT / "studies", tmp_path / "studies")
    record = result(label="A", score=1.0, tok_per_s=40.0, ttft_s=0.25).model_copy(
        update={"study": "_ci_smoke"}
    )
    path = tmp_path / "results/_ci_smoke/raw/run1/results.jsonl"
    write_jsonl(
        path, [record, result(label="B", score=1.0).model_copy(update={"study": "_ci_smoke"})]
    )
    text = path.read_text(encoding="utf-8").replace('"ttft_s":0.25', '"ttft_s":1' + "0" * 400, 1)
    assert "0" * 400 in text
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ServiceError, match="invalid record"):
        get_analysis(ServiceContext(root_dir=tmp_path), "_ci_smoke", run_id="run1")
    assert not (tmp_path / "results/_ci_smoke/analysis/summary.json").exists()


@pytest.mark.parametrize(
    ("window_us", "included"),
    [(50_000, True), (49_999, False), (50_001, True)],
)
def test_decode_window_threshold_is_unchanged_in_recorded_microseconds(
    window_us: int, included: bool
) -> None:
    from analysis.stats import _is_valid_speed_row

    ttft = 0.1
    # Recorded to six decimals, as the runner writes them.
    latency = round(ttft + window_us / 1e6, 6)
    row = {"error": None, "tok_per_s": 30.0, "ttft_s": ttft, "latency_s": latency}
    assert _is_valid_speed_row(row) is included


@pytest.mark.parametrize("value", [float("inf"), float("nan"), 10**400, "x", None, -1.0, 0.0])
def test_ttft_means_skip_unusable_values(value: Any) -> None:
    from analysis.stats import _valid_ttft

    assert _valid_ttft({"error": None, "ttft_s": value}) is None
    assert _valid_ttft({"error": None, "ttft_s": 0.5}) == 0.5
    assert _valid_ttft({"error": "timeout", "ttft_s": 0.5}) is None


# --- PR8 correction C03: overall and suite row identity ---


def _reserved_suite_summary(tmp_path: Path) -> dict[str, Any]:
    study = make_study(
        suites=["crucible_score", "s6_efficiency"],
        hypotheses=[
            {
                "id": "H1",
                "text": "A >= B",
                "check": {"metric": "crucible_score", "compare": ["A", "B"], "expect": ">="},
            }
        ],
    )
    records = [
        result(label=label, score=score, suite="crucible_score", seed=seed)
        for seed in range(1, 9)
        for label, score in (("A", 1.0), ("B", 0.0))
    ]
    return analyze_dataset(make_dataset(tmp_path, records=records, study=study))


def test_a_suite_named_like_the_overall_metric_keeps_a_distinct_row_identity(
    tmp_path: Path,
) -> None:
    summary = _reserved_suite_summary(tmp_path)
    rows = summary["comparison_summaries"]["all"][0]["rows"]
    # Same metric string, two identities: the CI-only overall row and the suite row.
    assert [row["metric"] for row in rows] == ["crucible_score", "crucible_score"]
    assert [(row["kind"], row["suite"]) for row in rows] == [
        ("overall", None),
        ("suite", "crucible_score"),
    ]
    assert rows[0]["p"] is None and rows[0]["p_holm"] is None
    assert rows[1]["p"] is not None and rows[1]["p_holm"] is not None
    # Built-in precedence is kept for hypotheses, and disclosed.
    warning = next(
        w for w in summary["warnings"] if w.get("code") == "hypothesis_metric_is_builtin"
    )
    assert warning["source"] == "H1" and "built-in metric" in warning["message"]
    json.dumps(summary, allow_nan=False)


def test_ordinary_suites_get_no_builtin_metric_warning(tmp_path: Path) -> None:
    records = [
        result(label=label, score=score, seed=seed)
        for seed in range(1, 4)
        for label, score in (("A", 1.0), ("B", 0.5))
    ]
    study = make_study(
        hypotheses=[
            {
                "id": "H1",
                "text": "A >= B",
                "check": {"metric": "crucible_score", "compare": ["A", "B"], "expect": ">="},
            }
        ]
    )
    summary = analyze_dataset(make_dataset(tmp_path, records=records, study=study))
    assert not any(w.get("code") == "hypothesis_metric_is_builtin" for w in summary["warnings"])
    rows = summary["comparison_summaries"]["all"][0]["rows"]
    assert [(row["kind"], row["suite"]) for row in rows] == [
        ("overall", None),
        ("suite", "quality"),
    ]
