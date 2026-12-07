from suites.s6_efficiency.token_efficiency import compute


def test_tokens_per_correct_counts_errors_and_excludes_measurements() -> None:
    rows = [
        {
            "suite": "s1_coding",
            "model_id": "m",
            "thinking": False,
            "passed": True,
            "completion_tokens": 10,
            "reasoning_tokens": 2,
        },
        {
            "suite": "s1_coding",
            "model_id": "m",
            "thinking": False,
            "passed": False,
            "completion_tokens": 20,
            "reasoning_tokens": 4,
            "error": "timeout",
        },
        {
            "suite": "s6_efficiency",
            "model_id": "m",
            "thinking": False,
            "passed": True,
            "completion_tokens": 99,
        },
    ]
    value = compute(rows)[("m", False, "s1_coding")]
    assert value["completion_tokens_per_correct"] == 30
    assert value["reasoning_tokens_per_correct"] == 6
