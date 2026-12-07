"""Tests for runner single-writer locking, crash recovery, and resume."""

from __future__ import annotations

from pathlib import Path

import pytest
from crucible.backends.base import BackendError, LoadedInfo
from crucible.mock_backend import MockBackendConfig, MockServerThread
from crucible.runner import (
    RunConfig,
    RunLock,
    RunLockError,
    execute_run,
    recover_and_index_jsonl,
)
from crucible.schema import Completion, Grade, Result, Task

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_tool_study(study_dir: Path, suite_name: str) -> None:
    study_dir.mkdir(parents=True)
    (study_dir / "study.yaml").write_text(
        f"""
name: tool_study
title: Tool study
models:
  A: _mock-a
  B: _mock-b
thinking_modes: [off]
suites: [{suite_name}]
seeds:
  public: [1]
""",
        encoding="utf-8",
    )


def test_runner_tool_loop_finishes_and_records_trace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from crucible.registry import register_suite

    @register_suite("_tool_done")
    class _ToolDone:
        name = "_tool_done"

        def generate(self, seed: int, n: int, options: dict) -> list[Task]:
            return [
                Task(task_id="tool", suite=self.name, seed_set="public", seed=seed, prompt="tool")
            ]

        def build_messages(self, task: Task) -> dict:
            return {
                "messages": [{"role": "user", "content": task.prompt}],
                "tools": [{"type": "function"}],
                "max_turns": 3,
            }

        def tool_executor(self, task: Task):
            return lambda name, args: "tool result"

        def grade(self, task: Task, completion: Completion) -> Grade:
            return Grade(score=1.0, passed=True)

    monkeypatch.setattr(
        "crucible.client.OpenAIClient.chat_loop",
        lambda self, *args, **kwargs: Completion(
            text="finished", messages=[{"role": "tool", "content": "trace"}]
        ),
    )
    _write_tool_study(tmp_path / "studies" / "tool_study", "_tool_done")
    summary = execute_run(
        RunConfig(
            study_dir=tmp_path / "studies" / "tool_study",
            models_dir=REPO_ROOT / "models",
            results_dir=tmp_path / "results",
            run_id="tool_done",
            model_labels=["A"],
        ),
        backend_factory=lambda model: _FakeBackend(),
    )
    assert summary.status == "done"
    output = next((tmp_path / "results" / "tool_study" / "outputs" / "tool_done").glob("*.json"))
    assert output.read_text(encoding="utf-8").find("tool_trace") >= 0


def test_runner_tool_loop_limit_is_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from crucible.registry import register_suite

    @register_suite("_tool_limit")
    class _ToolLimit:
        name = "_tool_limit"

        def generate(self, seed: int, n: int, options: dict) -> list[Task]:
            return [
                Task(task_id="tool", suite=self.name, seed_set="public", seed=seed, prompt="tool")
            ]

        def build_messages(self, task: Task) -> dict:
            return {
                "messages": [{"role": "user", "content": "tool"}],
                "tools": [{"type": "function"}],
                "max_turns": 1,
            }

        def tool_executor(self, task: Task):
            return lambda name, args: "tool result"

        def grade(self, task: Task, completion: Completion) -> Grade:
            return Grade(score=1.0, passed=True)

    monkeypatch.setattr(
        "crucible.client.OpenAIClient.chat_loop",
        lambda self, *args, **kwargs: Completion(text="", error="tool_loop_limit"),
    )
    _write_tool_study(tmp_path / "studies" / "tool_study", "_tool_limit")
    summary = execute_run(
        RunConfig(
            study_dir=tmp_path / "studies" / "tool_study",
            models_dir=REPO_ROOT / "models",
            results_dir=tmp_path / "results",
            run_id="tool_limit",
            model_labels=["A"],
        ),
        backend_factory=lambda model: _FakeBackend(),
    )
    assert summary.status == "done"
    assert summary.errors_by_type["tool_loop_limit"] == 1


class _FakeBackend:
    def managed(self, model):
        return True

    def prepare(self, model):
        return None

    def verify(self, model):
        return LoadedInfo(
            model_key=model.serving.server_model_key, loaded_ctx=model.serving.ctx_len
        )

    def env_info(self):
        return {"backend": "fake", "engine": "fake"}

    def teardown(self, model):
        return None


def test_managed_backend_is_torn_down_when_verify_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _FailingBackend(_FakeBackend):
        def __init__(self) -> None:
            self.torn_down = False

        def verify(self, model):
            raise BackendError("verification failed")

        def teardown(self, model):
            self.torn_down = True

    backend = _FailingBackend()
    study_dir = tmp_path / "studies" / "teardown_study"
    study_dir.mkdir(parents=True)
    (study_dir / "study.yaml").write_text(
        """
name: teardown_study
title: Teardown study
models:
  A: _mock-a
  B: _mock-b
thinking_modes: [off]
suites: [_smoke_math]
seeds:
  public: [1]
""",
        encoding="utf-8",
    )
    with pytest.raises(BackendError):
        execute_run(
            RunConfig(
                study_dir=study_dir,
                models_dir=REPO_ROOT / "models",
                results_dir=tmp_path / "results",
                run_id="teardown",
                model_labels=["A"],
            ),
            backend_factory=lambda model: backend,
        )
    assert backend.torn_down is True


def test_run_lock_fails_closed_on_second_writer(tmp_path: Path) -> None:
    lock_path = tmp_path / "run.lock"
    lock1 = RunLock(lock_path)
    lock2 = RunLock(lock_path)
    lock1.acquire()
    try:
        with pytest.raises(RunLockError, match="Run lock already held"):
            lock2.acquire()
    finally:
        lock1.release()
    # Acquires cleanly after release
    lock2.acquire()
    lock2.release()


def test_runner_resume_skips_completed_and_quarantines_corrupt_tail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = MockBackendConfig(model_id="mock-model-a")
    with MockServerThread(cfg) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        results_dir = tmp_path / "results"
        run_cfg = RunConfig(
            study_dir=REPO_ROOT / "studies" / "_ci_smoke",
            models_dir=REPO_ROOT / "models",
            results_dir=results_dir,
            run_id="test_resume_run",
            client_retry_delays=(0.01,),
        )

        # Pause after 2 tasks
        seen = {"count": 0}

        def _pause_after_two() -> bool:
            return seen["count"] >= 2

        def _on_event(ev_type: str, data: dict) -> None:
            if ev_type == "task_result":
                seen["count"] += 1

        summary1 = execute_run(run_cfg, should_pause=_pause_after_two, on_event=_on_event)
        assert summary1.status == "paused"
        assert summary1.tasks_done == 2
        assert summary1.tasks_total == 12  # _mock-a (on+off)*2*2=8 + _mock-b (off)*2*2=4

        # Simulate crash mid-JSONL write by appending a corrupt partial line
        jsonl_path = summary1.jsonl_path
        with jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write('{"study": "_ci_smoke", "partial_corrupt')

        # Resume must quarantine corrupt line and finish remaining 10 tasks without duplicates
        summary2 = execute_run(run_cfg)
        assert summary2.status == "done"
        assert summary2.tasks_done == 12
        assert any("Quarantined corrupt trailing JSONL line" in w for w in summary2.warnings)
        assert jsonl_path.with_name("results.jsonl.corrupt").exists()

        lines = [ln for ln in jsonl_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert len(lines) == 12
        for ln in lines:
            Result.model_validate_json(ln)


def test_recover_missing_output_ref_marks_incomplete(tmp_path: Path) -> None:
    study_results = tmp_path / "results" / "_ci_smoke"
    jsonl_path = study_results / "raw" / "r1" / "results.jsonl"
    jsonl_path.parent.mkdir(parents=True)
    rec = Result(
        study="_ci_smoke",
        run_id="r1",
        suite="_smoke_math",
        task_id="smoke-math-0000",
        seed_set="public",
        seed=1,
        model_id="_mock-a",
        model_label="A",
        thinking=True,
        score=1.0,
        passed=True,
        output_ref="outputs/r1/missing.json",
    )
    jsonl_path.write_text(rec.model_dump_json() + "\n", encoding="utf-8")
    idx, warnings = recover_and_index_jsonl(jsonl_path, study_results)
    assert idx == {}
    assert any("Missing output_ref" in w for w in warnings)


def test_private_seeds_masked_in_results_and_outputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CRUCIBLE_PRIVATE_SEEDS", "999")
    monkeypatch.setenv("CRUCIBLE_SEED_HMAC_KEY", "unit-test-hmac-key")

    # Create a temp study with private_env configured
    study_dir = tmp_path / "studies" / "priv_test"
    study_dir.mkdir(parents=True)
    (study_dir / "study.yaml").write_text(
        """
name: priv_test
title: Private Seed Test
models:
  A: _mock-a
  B: _mock-b
thinking_modes: [off]
suites: [_smoke_math]
suite_options:
  _smoke_math: { n_tasks: 1 }
seeds:
  public: [1]
  private_env: CRUCIBLE_PRIVATE_SEEDS
score_weights: default
""",
        encoding="utf-8",
    )

    cfg = MockBackendConfig(model_id="mock-model-a")
    with MockServerThread(cfg) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        summary = execute_run(
            RunConfig(
                study_dir=study_dir,
                models_dir=REPO_ROOT / "models",
                results_dir=tmp_path / "results",
                run_id="priv_run",
                seed_set="private",
                client_retry_delays=(0.01,),
            )
        )
        assert summary.status == "done"
        raw_text = summary.jsonl_path.read_text(encoding="utf-8")
        assert "999" not in raw_text
        assert "seed_key" not in raw_text
        rec = Result.model_validate_json(raw_text.splitlines()[0])
        assert rec.content_masked is True
        assert isinstance(rec.seed, str) and rec.seed.startswith("#")
        assert "seed_key" not in rec.meta

        # Resume must skip all already-completed private-seed tasks using seed_index.json
        resumed = execute_run(
            RunConfig(
                study_dir=study_dir,
                models_dir=REPO_ROOT / "models",
                results_dir=tmp_path / "results",
                run_id="priv_run",
                seed_set="private",
                client_retry_delays=(0.01,),
            )
        )
        assert resumed.status == "done"
        assert resumed.tasks_done == summary.tasks_done
        assert len(summary.jsonl_path.read_text(encoding="utf-8").splitlines()) == 2
        from crucible.service.results import validate_run_results

        validation = validate_run_results(summary.jsonl_path.parent)
        assert validation["valid"] is True


def test_s16_malformed_private_seed_not_echoed(monkeypatch: pytest.MonkeyPatch) -> None:
    from crucible.runner import parse_private_seeds
    from crucible.schema import StudySpec

    monkeypatch.setenv("CRUCIBLE_PRIVATE_SEEDS", "10,91337x")
    study = StudySpec(
        name="s16_test",
        title="S16",
        models={"A": "_mock-a", "B": "_mock-b"},
        thinking_modes=["off"],
        suites=["_smoke_math"],
        seeds={"public": [1], "private_env": "CRUCIBLE_PRIVATE_SEEDS"},
    )
    with pytest.raises(ValueError) as exc_info:
        parse_private_seeds(study)
    assert "91337x" not in str(exc_info.value)
    assert "entry #2" in str(exc_info.value)


def test_s7_grader_exception_quarantined_and_run_continues(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from crucible.registry import register_suite
    from crucible.schema import Grade, Task

    @register_suite("_s7_crash_suite")
    class _CrashSuite:
        name = "_s7_crash_suite"

        def generate(self, seed: int, n: int, options: dict) -> list[Task]:
            return [
                Task(task_id="t0", suite=self.name, seed_set="public", seed=seed, prompt="1+1"),
                Task(task_id="t1", suite=self.name, seed_set="public", seed=seed, prompt="2+2"),
            ]

        def build_messages(self, task: Task) -> dict:
            return {"messages": [{"role": "user", "content": task.prompt or ""}]}

        def grade(self, task: Task, completion: Completion) -> Grade:
            if task.task_id == "t0":
                raise RuntimeError("secret_internal_grader_boom")
            return Grade(score=1.0, passed=True)

    study_dir = tmp_path / "studies" / "s7_study"
    study_dir.mkdir(parents=True)
    (study_dir / "study.yaml").write_text(
        """
name: s7_study
title: S7
models:
  A: _mock-a
  B: _mock-b
thinking_modes: [off]
suites: [_s7_crash_suite]
seeds:
  public: [1]
""",
        encoding="utf-8",
    )
    with MockServerThread(MockBackendConfig(model_id="mock-model-a")) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        summary = execute_run(
            RunConfig(
                study_dir=study_dir,
                models_dir=REPO_ROOT / "models",
                results_dir=tmp_path / "results",
                run_id="s7_run",
                model_labels=["A"],
                client_retry_delays=(0.01,),
            )
        )
        assert summary.status == "done"
        assert summary.tasks_done == 2
        recs = [
            Result.model_validate_json(ln)
            for ln in summary.jsonl_path.read_text(encoding="utf-8").splitlines()
            if ln.strip()
        ]
        assert recs[0].error == "parse_error"
        assert recs[0].score == 0.0
        assert recs[1].passed is True


def test_s1_external_control_file_stops_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from crucible.runner import atomic_write_json

    with MockServerThread(MockBackendConfig(model_id="mock-model-a", latency_s=0.02)) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        results_dir = tmp_path / "results"
        control_path = results_dir / "_ci_smoke" / "runs" / "ctrl_run" / "control.json"

        def _on_event(ev: str, _data: dict) -> None:
            if ev == "task_result":
                atomic_write_json(control_path, {"action": "cancel"})

        summary = execute_run(
            RunConfig(
                study_dir=REPO_ROOT / "studies" / "_ci_smoke",
                models_dir=REPO_ROOT / "models",
                results_dir=results_dir,
                run_id="ctrl_run",
                client_retry_delays=(0.01,),
            ),
            on_event=_on_event,
        )
        assert summary.status == "cancelled"
        assert summary.tasks_done < summary.tasks_total
