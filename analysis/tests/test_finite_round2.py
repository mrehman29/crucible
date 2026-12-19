"""Independent finite-boundary controls and narrow restored mutations."""

import json
import math
from fractions import Fraction
from pathlib import Path

import pytest

from analysis import stats
from analysis._io import atomic_write_json
from analysis.load import AnalysisError

from .conftest import make_dataset, make_study, result


@pytest.mark.parametrize(
    "values",
    [
        [1e308, 1e308],
        [1e308, 1e308, -1e308],
        [float.fromhex("0x1.fffffffffffffp+1023")] * 2,
        [1.0, 2.0, 4.0],
    ],
)
def test_finite_mean_fraction_oracle(values):
    exact = float(sum(map(Fraction, values), Fraction()) / len(values))
    assert stats._finite_mean(values) == exact


@pytest.mark.parametrize(
    "a,b",
    [
        ([1e308, 1e308], [1e308, 1e308]),
        ([1.0, 1.0], [1e308, 1e308]),
        ([1e308, 1e308], [1.0, 1.0]),
        ([2.0, 4.0], [1.0, 2.0]),
    ],
)
def test_finite_ratio_fraction_oracle(a, b):
    exact = sum(map(Fraction, a), Fraction()) / sum(map(Fraction, b), Fraction())
    assert stats._finite_ratio(a, b) == float(exact)


def test_denominator_overflow_output_only_mutation(monkeypatch):
    a, b = [1.0, 1.0], [1e308, 1e308]
    assert stats._finite_ratio(a, b) > 0
    monkeypatch.setattr(stats, "_finite_ratio", lambda a, b: sum(a) / sum(b))
    assert stats._finite_ratio(a, b) == 0  # narrow original bug killed by oracle


def test_mean_fallback_mutation(monkeypatch):
    assert stats._finite_mean([1e308, 1e308]) == 1e308
    monkeypatch.setattr(stats, "_finite_mean", lambda values: sum(values) / len(values))
    assert not math.isfinite(stats._finite_mean([1e308, 1e308]))


def test_bootstrap_whole_ci_not_trimmed(monkeypatch):
    monkeypatch.setattr(stats, "BOOTSTRAP_RESAMPLES", 100)
    assert stats.bootstrap_ci([math.nan, 1.0]) == [None, None]
    assert stats.bootstrap_ci([1e308, 1e308]) == [1e308, 1e308]
    assert stats.bootstrap_ci([1.0, 2.0]) == [1.0, 2.0]


def pair(task, a, b):
    base = {"suite": "quality", "task_id": task, "error": None}
    return ({**base, "tok_per_s": a}, {**base, "tok_per_s": b})


def test_pair_quotient_overflow_whole_ci_and_mutation(monkeypatch):
    pairs = [pair("a", 1e308, 5e-324), pair("b", 1.0, 1.0)]
    reasons = []
    assert stats._cluster_speed_ratio(pairs, reasons) == (1e308, [None, None], 2)
    assert any("per-pair quotient" in reason and "1 pairs" in reason for reason in reasons)
    exact = Fraction(1e308) / Fraction(5e-324)
    with pytest.raises(OverflowError):
        float(exact)
    monkeypatch.setattr(stats, "_finite_divide", lambda a, b: a / b)
    assert stats._cluster_speed_ratio(pairs)[0] is not None


def test_strict_writer_refusal_keeps_prior_bytes(tmp_path):
    target = tmp_path / "summary.json"
    atomic_write_json(target, {"value": 1.0})
    prior = target.read_bytes()
    with pytest.raises(AnalysisError, match="strict JSON"):
        atomic_write_json(target, {"value": math.inf})
    assert target.read_bytes() == prior
    assert list(tmp_path.iterdir()) == [target]


def test_ordinary_summary_bytes_identical_to_6bac(tmp_path, monkeypatch):
    import analysis.charts

    monkeypatch.setattr(analysis.charts, "render_all", lambda **kwargs: [])
    original = (
        Path(__file__).parent / "fixtures/historical" / "6bac259_analysis_stats.py"
    ).read_text()
    namespace = {"__name__": "analysis._round2_original", "__package__": "analysis"}
    exec(compile(original, "6bac259:analysis/stats.py", "exec"), namespace)
    dataset = make_dataset(
        tmp_path,
        records=[
            result(label=label, score=score, seed=seed, tok_per_s=speed)
            for seed in (1, 2, 3)
            for label, score, speed in (("A", 0.5, 40.1), ("B", 1.0, 20.3))
        ],
    )
    before = namespace["analyze_dataset"](dataset)
    before_bytes = (dataset.analysis_dir / "summary.json").read_bytes()
    after = stats.analyze_dataset(dataset)
    assert json.dumps(before, allow_nan=False) == json.dumps(after, allow_nan=False)
    assert (dataset.analysis_dir / "summary.json").read_bytes() == before_bytes


def test_nonfinite_v15_cache_recomputed_and_lenient_mutation(tmp_path, monkeypatch):
    import dataclasses

    import analysis
    import analysis.charts

    dataset = make_dataset(tmp_path, records=[result(label="A", score=1)])
    rows = [dict(row, completion_tokens=10**400) for row in dataset.records]
    dataset = dataclasses.replace(dataset, records=tuple(rows))
    monkeypatch.setattr(analysis, "load_dataset", lambda *args, **kwargs: dataset)
    monkeypatch.setattr(analysis, "_inputs_fingerprint", lambda *args, **kwargs: "fixed")
    monkeypatch.setattr(analysis, "_charts_are_complete", lambda path: True)
    monkeypatch.setattr(analysis.charts, "render_all", lambda **kwargs: [])
    target = dataset.analysis_dir / "summary.json"
    target.parent.mkdir(parents=True)
    cache = {
        "run_id": dataset.run_id,
        "inputs_fingerprint": "fixed",
        "analysis_version": analysis.ANALYSIS_VERSION,
        "source_files": list(dataset.source_files),
        "requested_scope": {"kind": "pooled"},
        "bad": math.inf,
    }
    planted = json.dumps(cache)
    target.write_text(planted)
    fresh = analysis.analyze_study(study="fixture")
    assert fresh["efficiency"]["A"]["tokens_per_correct"] is None
    assert any(w["code"] == "aggregate_not_representable" for w in fresh["warnings"])
    json.loads(target.read_text(), parse_constant=lambda token: pytest.fail(token))
    target.write_text(planted)
    monkeypatch.setattr(analysis, "_reject_nonfinite_constant", lambda token: math.inf)
    # Round3 adds a second strictness gate after captured-cache parsing. Restore both
    # lenient gates to model the original unsafe reuse rather than weakening the control.
    from crucible.service import report_evidence

    monkeypatch.setattr(report_evidence, "require_plain_json", lambda value: None)
    assert "bad" in analysis.analyze_study(study="fixture")


def test_cached_source_rewrite_uses_strict_writer(tmp_path, monkeypatch):
    import analysis

    dataset = make_dataset(tmp_path, records=[result(label="A", score=1)])
    monkeypatch.setattr(analysis, "load_dataset", lambda *args, **kwargs: dataset)
    monkeypatch.setattr(analysis, "_inputs_fingerprint", lambda *args, **kwargs: "fixed")
    monkeypatch.setattr(analysis, "_charts_are_complete", lambda path: True)
    target = dataset.analysis_dir / "summary.json"
    target.parent.mkdir(parents=True)
    atomic_write_json(
        target,
        {
            "run_id": dataset.run_id,
            "inputs_fingerprint": "fixed",
            "analysis_version": analysis.ANALYSIS_VERSION,
            "source_files": ["old"],
            "requested_scope": {"kind": "pooled"},
        },
    )
    calls = []
    writer = analysis.atomic_write_json

    def observe(path, data):
        calls.append(path)
        writer(path, data)

    monkeypatch.setattr(analysis, "atomic_write_json", observe)
    monkeypatch.setattr(
        analysis, "analyze_dataset", lambda *args, **kwargs: pytest.fail("cache miss")
    )
    assert analysis.analyze_study(study="fixture")["source_files"] == list(dataset.source_files)
    assert calls == [target]
    json.loads(target.read_text(), parse_constant=lambda token: pytest.fail(token))


def test_cache_overflowing_exponent_refused():
    import analysis

    with pytest.raises(ValueError, match="unrepresentable"):
        json.loads('{"value":1e999}', parse_float=analysis._parse_finite_float)
    assert json.loads('{"value":1.25}', parse_float=analysis._parse_finite_float) == {"value": 1.25}


def test_weighted_product_overflow_fraction_oracle():
    values = [(100.0, 1e308), (50.0, 1e308)]
    oracle = sum((Fraction(v) * Fraction(w) for v, w in values), Fraction()) / sum(
        (Fraction(w) for _, w in values), Fraction()
    )
    assert stats._finite_weighted_mean(values) == float(oracle) == 75.0


def test_undefined_ratio_reasons_distinguish_causes():
    reasons = []
    assert stats._cluster_ratio([pair("a", 1.0, 0.0)], lambda r: r["tok_per_s"], reasons)[0] is None
    assert reasons == ["undefined estimate: ratio denominator nonpositive"]
    reasons = []
    assert (
        stats._cluster_ratio([pair("a", 1e308, 5e-324)], lambda r: r["tok_per_s"], reasons)[0]
        is None
    )
    assert reasons == ["undefined estimate: aggregate not representable"]


@pytest.mark.parametrize("tasks", [1, 2])
def test_admitted_weighted_denormal_ratio_reason_warning_and_control(tmp_path, tasks):
    study = make_study(
        suites=["quality"],
        hypotheses=[
            {
                "id": "H1",
                "text": "A ratio B",
                "check": {
                    "metric": "crucible_score",
                    "compare": ["A", "B"],
                    "expect": "ratio>=1",
                },
            }
        ],
    )
    for b_score in (0.5, 5e-324):
        records = [
            result(label=label, score=1.0 if label == "A" else b_score, seed=seed)
            for seed in range(1, tasks + 1)
            for label in ("A", "B")
        ]
        dataset = make_dataset(tmp_path, records=records, study=study)
        summary = stats.analyze_dataset(dataset)
        hypothesis = summary["hypotheses"][0]
        if b_score == 0.5:
            assert hypothesis["observed"] == 2.0
            assert hypothesis["ci"] == ([2.0, 2.0] if tasks == 2 else [None, None])
            assert "aggregate not representable" not in hypothesis["reason"]
            assert not any(w["code"] == "aggregate_not_representable" for w in summary["warnings"])
        else:
            assert hypothesis["values"]["b"] > 0
            assert hypothesis["observed"] is None and hypothesis["ci"] == [None, None]
            assert hypothesis["verdict"] == "inconclusive"
            assert "aggregate not representable" in hypothesis["reason"]
            if tasks == 2:
                assert "10000 of 10000" in hypothesis["reason"]
                assert "0 denominator nonpositive" in hypothesis["reason"]
            warning = next(
                w for w in summary["warnings"] if w["code"] == "aggregate_not_representable"
            )
            assert warning["count"] == tasks and warning["path"] == "hypotheses/0"
            json.loads(
                (dataset.analysis_dir / "summary.json").read_text(),
                parse_constant=lambda token: pytest.fail(token),
            )


def test_weighted_denormal_cause_mutation(monkeypatch, tmp_path):
    import inspect

    study = make_study(
        suites=["quality"],
        hypotheses=[
            {
                "id": "H1",
                "text": "A ratio B",
                "check": {
                    "metric": "crucible_score",
                    "compare": ["A", "B"],
                    "expect": "ratio>=1",
                },
            }
        ],
    )
    dataset = make_dataset(
        tmp_path,
        study=study,
        records=[
            result(label=label, score=1.0 if label == "A" else 5e-324, seed=seed)
            for seed in (1, 2)
            for label in ("A", "B")
        ],
    )
    assert "aggregate not representable" in stats._hypotheses(dataset)[0]["reason"]
    source = inspect.getsource(stats._cluster_score_differences)
    mutated = source.replace("if nonfinite:", "if False:", 1)
    assert mutated != source
    namespace = dict(stats.__dict__)
    exec(compile(mutated, "round2-weighted-cause-mutant", "exec"), namespace)
    monkeypatch.setattr(
        stats, "_cluster_score_differences", namespace["_cluster_score_differences"]
    )
    reason = stats._hypotheses(dataset)[0]["reason"]
    assert "aggregate not representable" not in reason
    assert "denominator was not positive" in reason
