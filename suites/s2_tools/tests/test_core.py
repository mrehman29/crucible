import json

from crucible.schema import Completion
from suites.s2_tools.generator import generate_tasks
from suites.s2_tools.schema_check import validate
from suites.s2_tools.world import World


def test_default_quota_and_determinism() -> None:
    tasks = generate_tasks(1, 150, {})
    assert len(tasks) == 150
    assert [task.model_dump() for task in tasks] == [
        task.model_dump() for task in generate_tasks(1, 150, {})
    ]


def test_world_mutation_diff() -> None:
    world = World("one")
    order = world.orders[0]
    result = world.call("refund_order", {"order_id": order["id"]})
    assert result["status"] == "refunded"
    assert world.state_diff()


def test_zero_denominator_no_tool_is_zero() -> None:
    from suites.s2_tools.grader import grade_completion

    task = generate_tasks(1, 1, {"categories": {"no_tool": 1}})[0]
    assert grade_completion(task, Completion(text="", messages=[])).score == 0.0


def test_schema_rejects_extra_properties() -> None:
    errors = validate(
        {"name": "x", "extra": 1},
        {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
            "additionalProperties": False,
        },
    )
    assert errors


def test_all_categories_have_real_tasks_and_distractors() -> None:
    tasks = generate_tasks(
        7,
        6,
        {
            "categories": {
                category: 1
                for category in (
                    "single",
                    "parallel",
                    "multi_step",
                    "arg_reasoning",
                    "distractors",
                    "no_tool",
                )
            }
        },
    )
    assert {task.bucket for task in tasks} == {
        "single",
        "parallel",
        "multi_step",
        "arg_reasoning",
        "distractors",
        "no_tool",
    }
    distractors = next(task for task in tasks if task.bucket == "distractors")
    assert 15 <= len(distractors.meta["tool_names"]) - 7 <= 30
    assert "Book me a flight" in next(task for task in tasks if task.bucket == "no_tool").prompt


def test_grader_rejects_bad_trace_even_when_required_call_matches() -> None:
    from suites.s2_tools.grader import grade_completion

    task = generate_tasks(1, 1, {"categories": {"single": 1}})[0]
    required = task.meta["golden"]["calls"][0]
    completion = Completion(
        text="u000",
        messages=[
            {
                "role": "assistant",
                "tool_calls": [
                    {
                        "function": {
                            "name": required["name"],
                            "arguments": json.dumps(required["args"]),
                        }
                    },
                    {"function": {"name": "find_user", "arguments": "{"}},
                ],
            },
            {"role": "assistant", "content": "u000"},
        ],
    )
    grade = grade_completion(task, completion)
    assert grade.score < 1.0
    assert grade.detail["counters"]["invalid_json_args"] == 1


def test_grader_fails_closed_on_completion_error() -> None:
    from suites.s2_tools.grader import grade_completion

    task = generate_tasks(1, 1, {"categories": {"single": 1}})[0]
    grade = grade_completion(task, Completion(text="", messages=[], error="api_error"))
    assert grade.score == 0.0
