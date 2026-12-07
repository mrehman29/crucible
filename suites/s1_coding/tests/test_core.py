from pathlib import Path
from typing import cast

from crucible.schema import Completion, Task
from suites.s1_coding.generator import generate_tasks
from suites.s1_coding.patch import apply
from suites.s1_coding.suite import S1CodingSuite


def test_generation_is_seeded() -> None:
    left = generate_tasks(1, 7, {})
    right = generate_tasks(1, 7, {})
    assert [task.model_dump() for task in left] == [task.model_dump() for task in right]


def test_patch_changes_file(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("one\ntwo\n")
    apply(tmp_path, "--- a/a.txt\n+++ b/a.txt\n@@\n one\n-two\n+three\n")
    assert (tmp_path / "a.txt").read_text() == "one\nthree\n"


def test_tool_schemas_are_closed() -> None:
    task = Task(task_id="x", suite="s1_coding", seed_set="public", seed=1, prompt="x")
    schemas = cast(list[dict[str, object]], S1CodingSuite().build_messages(task)["tools"])
    assert all("function" in tool for tool in schemas)


def test_infra_failure_is_replayed_from_recorded_output() -> None:
    task = Task(
        task_id="x",
        suite="s1_coding",
        seed_set="public",
        seed=1,
        meta={"hidden": {"total": 1, "passed": 1}},
    )
    completion = Completion(
        text="",
        messages=[
            {
                "role": "assistant",
                "tool_calls": [{"function": {"name": "run_tests", "arguments": "{}"}}],
            },
            {"role": "tool", "content": "ERROR: test runner unavailable"},
        ],
    )
    try:
        S1CodingSuite().grade(task, completion)
    except RuntimeError as exc:
        assert str(exc) == "SandboxUnavailable"
    else:
        raise AssertionError("infrastructure failure was not raised")
