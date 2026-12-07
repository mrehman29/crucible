from crucible.schema import Task
from suites.s1_coding.workspace import Workspace


def test_workspace_rejects_escape_and_git_writes() -> None:
    workspace = Workspace(Task(task_id="x", suite="s1_coding", seed_set="public", seed=1))
    assert workspace.execute("read_file", {"path": "../hidden_tests/x"}).startswith("ERROR:")
    assert workspace.execute("write_file", {"path": ".git/config", "content": "x"}).startswith(
        "ERROR:"
    )
