from typing import Any

from suites.s6_efficiency.bench import plan, stats, summarize, summarize_file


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


def test_summary_handles_null_result_record_environment_values() -> None:
    result = summarize([{**row("gen256", 77), "env": {"offload_layers": None}}])

    assert result["measurements"][0]["flags"]["cpu_offload"] is False


def test_summary_uses_server_stats_baseline_and_memory_peaks(tmp_path) -> None:
    import json

    rows = [
        row("baseline", 0, 0.2),
        row("baseline", 0, 0.4),
        {**row("pp512", 0), "prompt_tokens": 100, "server_stats": {"ttft_s": 0.25}},
        {**row("gen256", 0), "server_stats": {"tok_per_s": 77, "ttft_s": 0.5}},
        {
            "suite": "s1_coding",
            "model_id": "m",
            "model_label": "M",
            "thinking": False,
            "passed": True,
            "completion_tokens": 20,
            "reasoning_tokens": 2,
        },
    ]
    memory = [
        {"kind": "header", "label": "M", "ctx": 4096},
        {"kind": "sample", "gpu": [{"used_mb": 100}], "sys_used_mb": 300},
        {"kind": "sample", "gpu": [{"used_mb": 140}], "sys_used_mb": 250},
    ]
    summary = summarize(rows, memory)
    pp = next(item for item in summary["measurements"] if item["bucket"] == "pp512")
    assert pp["stats"]["pp_tok_per_s"]["median"] == 400
    assert summary["memory"][0]["peak_gpu_used_mb"] == 140
    assert summary["tokens_per_correct"]["m|False|s1_coding"]["completion_tokens_per_correct"] == 20
    results = tmp_path / "results.jsonl"
    results.write_text("\n".join(json.dumps(value) for value in rows) + "\n\n")
    out = tmp_path / "derived" / "summary.json"
    summarize_file(results, out)
    assert out.exists()


def test_summary_excludes_non_s6_rows_from_measurements() -> None:
    summary = summarize([row("gen256", 77), {"suite": "s1_coding", "meta": {}}])
    assert [item["bucket"] for item in summary["measurements"]] == ["gen256"]
