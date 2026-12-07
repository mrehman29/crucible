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
