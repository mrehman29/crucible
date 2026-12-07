"""Tests for crucible/registry.py."""

from __future__ import annotations

from pathlib import Path

import pytest
from crucible import smoke_suite as _smoke_suite  # noqa: F401
from crucible.registry import (
    get_backend,
    get_chart,
    get_reasoning_toggle,
    get_suite,
    list_suites,
    register_chart,
    register_suite,
)
from crucible.schema import Completion, Grade, Task


def test_builtin_smoke_suite_registered() -> None:
    assert "_smoke_math" in list_suites()
    suite = get_suite("_smoke_math")
    assert suite.name == "_smoke_math"


def test_unknown_plugin_raises_key_error_with_registered_names() -> None:
    with pytest.raises(KeyError, match="_smoke_math"):
        get_suite("nonexistent_suite_xyz")
    with pytest.raises(KeyError, match="Unknown backend"):
        get_backend("nonexistent_backend_xyz")
    with pytest.raises(KeyError, match="Unknown chart"):
        get_chart("nonexistent_chart_xyz")
    with pytest.raises(KeyError, match="Unknown reasoning toggle"):
        get_reasoning_toggle("nonexistent_toggle_xyz")


def test_register_custom_suite_and_chart() -> None:
    @register_suite("_test_dummy_suite")
    class _DummySuite:
        name = "_test_dummy_suite"

        def generate(self, seed: int, n: int, options: dict) -> list[Task]:
            return []

        def build_messages(self, task: Task) -> dict:
            return {"messages": []}

        def grade(self, task: Task, completion: Completion) -> Grade:
            return Grade(score=1.0, passed=True)

    @register_chart("_test_dummy_chart")
    def _dummy_chart() -> str:
        return "ok"

    assert get_suite("_test_dummy_suite").name == "_test_dummy_suite"
    assert get_chart("_test_dummy_chart")() == "ok"


def test_load_plugins_discovers_temp_suite(tmp_path: Path) -> None:
    from crucible.registry import load_plugins

    suite_dir = tmp_path / "suites" / "s_dummy_plug"
    suite_dir.mkdir(parents=True)
    (suite_dir / "suite.py").write_text(
        """
from crucible.registry import register_suite
from crucible.schema import Completion, Grade, Task

@register_suite("s_dummy_plug")
class DummyPlugSuite:
    name = "s_dummy_plug"
    def generate(self, seed: int, n: int, options: dict) -> list[Task]:
        return []
    def build_messages(self, task: Task) -> dict:
        return {"messages": []}
    def grade(self, task: Task, completion: Completion) -> Grade:
        return Grade(score=1.0, passed=True)
""",
        encoding="utf-8",
    )
    loaded = load_plugins(tmp_path)
    assert "crucible_ext_suite_s_dummy_plug" in loaded
    assert "s_dummy_plug" in list_suites()
