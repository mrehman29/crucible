"""WP1 boundary test B3 for S5 response_format unsupported 400."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

_SUITES_DIR = str(Path(__file__).resolve().parent.parent.parent)
if _SUITES_DIR not in sys.path:
    sys.path.insert(0, _SUITES_DIR)

from crucible.backends.base import LoadedInfo  # noqa: E402
from crucible.client import OpenAIClient  # noqa: E402
from crucible.registry import get_suite, load_plugins  # noqa: E402
from crucible.runner import RunConfig, execute_run  # noqa: E402
from crucible.schema import Result  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent


class _FakeBackend:
    def managed(self, model: Any) -> bool:
        return True

    def prepare(self, model: Any) -> None:
        return None

    def verify(self, model: Any) -> LoadedInfo:
        return LoadedInfo(
            model_key=model.serving.server_model_key, loaded_ctx=model.serving.ctx_len
        )

    def env_info(self) -> dict[str, Any]:
        return {"backend": "fake", "engine": "fake"}

    def teardown(self, model: Any) -> None:
        return None


def test_b3_s5_rf_unsupported_400_no_retry_no_grader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B3: S5 -rf task with 400 'response_format not supported' -> api_error, 1 req, no grader."""
    load_plugins(REPO_ROOT)
    suite = get_suite("s5_ifeval")
    tasks = suite.generate(1, 2, {"types": ["json"], "n_tasks": 2})
    rf_task = next(t for t in tasks if t.meta.get("variant") == "rf")
    assert "response_format" in suite.build_messages(rf_task)

    requests_seen = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests_seen
        requests_seen += 1
        return httpx.Response(400, text='{"error": "response_format not supported"}')

    transport = httpx.MockTransport(handler)
    orig_init = OpenAIClient.__init__

    def patched_init(self: OpenAIClient, *args: Any, **kwargs: Any) -> None:
        kwargs["transport"] = transport
        kwargs["retry_delays"] = (0.0, 0.0, 0.0)
        orig_init(self, *args, **kwargs)

    monkeypatch.setattr("crucible.client.OpenAIClient.__init__", patched_init)

    grader_called = False
    orig_grade = type(suite).grade

    def spy_grade(self: Any, task: Any, completion: Any) -> Any:
        nonlocal grader_called
        grader_called = True
        return orig_grade(self, task, completion)

    monkeypatch.setattr(type(suite), "grade", spy_grade)

    study_dir = tmp_path / "studies" / "b3_rf_study"
    study_dir.mkdir(parents=True)
    (study_dir / "study.yaml").write_text(
        """
name: b3_rf_study
title: B3 RF study
models:
  A: _mock-a
  B: _mock-b
thinking_modes: [off]
suites: [s5_ifeval]
suite_options:
  s5_ifeval:
    types: [json]
    n_tasks: 2
seeds:
  public: [1]
""",
        encoding="utf-8",
    )

    summary = execute_run(
        RunConfig(
            study_dir=study_dir,
            models_dir=REPO_ROOT / "models",
            results_dir=tmp_path / "results",
            run_id="b3_rf",
            model_labels=["A"],
        ),
        backend_factory=lambda m: _FakeBackend(),
    )
    assert requests_seen == 2  # 1 request per task, no retries
    assert grader_called is False
    assert summary.errors_by_type["api_error"] == 2
    lines = (
        (tmp_path / "results" / "b3_rf_study" / "raw" / "b3_rf" / "results.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assert len(lines) == 2
    for line in lines:
        res = Result.model_validate_json(line)
        assert res.error == "api_error"
        assert res.score == 0.0
