from crucible.schema import Completion
from suites.s6_efficiency.bench import plan, stats
from suites.s6_efficiency.suite import S6EfficiencySuite


def test_default_plan_has_nineteen_tasks() -> None:
    assert len(plan(1)) == 19
    assert len(S6EfficiencySuite().generate(1, 2, {})) == 2


def test_stats_guard_small_samples() -> None:
    assert stats([10.0])["cv"] is None


def test_non_positive_ttft_is_invalid_rate() -> None:
    task = S6EfficiencySuite().generate(1, 1, {"prompt_lengths": [10]})[0]
    grade = S6EfficiencySuite().grade(task, Completion(text="", prompt_tokens=10, ttft_s=0))
    assert grade.detail["derived"]["pp_tok_per_s"] is None
