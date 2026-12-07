from suites.s1_coding.metrics import pass_at_1


def test_pass_at_one_averages_seed_rates() -> None:
    rows = [
        {"suite": "s1_coding", "model_id": "m", "thinking": False, "seed": 1, "score": 1},
        {"suite": "s1_coding", "model_id": "m", "thinking": False, "seed": 2, "score": 0},
    ]
    assert pass_at_1(rows)[("m", False)]["mean"] == 0.5
