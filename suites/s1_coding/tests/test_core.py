import json
import shutil
import subprocess
from pathlib import Path
from typing import cast

import pytest
from crucible.schema import Completion, Task
from suites.s1_coding.generator import generate_tasks
from suites.s1_coding.grader import grade_completion
from suites.s1_coding.patch import apply
from suites.s1_coding.sandbox import BwrapSandbox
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


def _task(sandbox: str = "trusted_local") -> Task:
    return generate_tasks(7, 1, {"categories": ["logic"], "sandbox": sandbox})[0]


def _completion(task: Task) -> Completion:
    patch = (
        Path(__file__).parents[1] / str(task.meta["task_dir_rel"]) / "solution.patch"
    ).read_text()
    return Completion(
        text="finished",
        messages=[
            {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "patch",
                        "function": {
                            "name": "apply_patch",
                            "arguments": json.dumps({"unified_diff": patch}),
                        },
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "patch", "content": "OK: patched"},
            {
                "role": "assistant",
                "tool_calls": [{"function": {"name": "finish", "arguments": "{}"}}],
            },
        ],
    )


def test_grade_completion_real_task_unmodified_scores_zero() -> None:
    grade = grade_completion(_task(), Completion(text="done"))
    assert grade.score == 0.0
    assert not grade.passed


def test_grade_completion_real_task_solution_patch_scores_one() -> None:
    grade = grade_completion(_task(), _completion(_task()))
    assert grade.score == 1.0
    assert grade.passed


def test_grade_completion_real_task_in_available_sandbox() -> None:
    if BwrapSandbox.available():
        kind = "bwrap"
    elif (
        shutil.which("docker")
        and subprocess.run(["docker", "info"], capture_output=True, timeout=5).returncode == 0
    ):
        kind = "docker"
    else:
        pytest.skip("no working bwrap or Docker sandbox")
    task = _task(kind)
    grade = grade_completion(task, _completion(task))
    assert grade.score == 1.0
