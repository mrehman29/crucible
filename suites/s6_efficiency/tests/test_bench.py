from typing import Any

from suites.s6_efficiency.bench import plan, stats, summarize


def row(bucket: str, speed: float, ttft: float = 0.1) -> dict[str, Any]:
    return {
        "suite": "s6_efficiency",
        "model_id": "m",
        "model_label": "M",
        "thinking": False,
        "meta": {"bucket": bucket, "derived": {"pp_tok_per_s": speed}},
        "tok_per_s": speed,
        "ttft_s": ttft,
        "completion_tokens": 256,
        "passed": True,
        "env": {},
        "server_stats": None,
    }


def test_plan_repeats_and_bucket_sizes() -> None:
    values = plan(1)
    assert len(values) == 19
    assert sum(item["bucket"] == "pp512" for item in values) == 3
    assert sum(item["bucket"] == "gen256" for item in values) == 3


def test_median_iqr_and_cv_flag() -> None:
    assert stats([1, 2, 3, 4, 5]) == {
        "n": 5,
        "median": 3,
        "p25": 2,
        "p75": 4,
        "iqr": 2,
        "cv": 0.5270462766947299,
    }
    stable = summarize([row("gen256", 100), row("gen256", 101), row("gen256", 99)])
    unstable = summarize([row("gen256", 10), row("gen256", 100), row("gen256", 10)])
    assert not stable["measurements"][0]["flags"]["unstable_cv"]
    assert unstable["measurements"][0]["flags"]["unstable_cv"]


def test_small_samples_have_no_cv() -> None:
    assert stats([1])["cv"] is None
