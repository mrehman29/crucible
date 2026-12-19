"""Tests for service worker persistence and startup crash recovery."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from crucible.mock_backend import MockBackendConfig, MockServerThread
from crucible.runner import RunConfig, RunLockError, atomic_write_json
from crucible.service import ServiceContext, ServiceError
from crucible.service import runs as svc_runs
from crucible.service.worker import RunWorkerManager

REPO_ROOT = Path(__file__).resolve().parent.parent


def _setup_workspace(tmp_path: Path) -> ServiceContext:
    models_dir = tmp_path / "models"
    studies_dir = tmp_path / "studies"
    shutil.copytree(REPO_ROOT / "models", models_dir)
    shutil.copytree(REPO_ROOT / "studies", studies_dir)
    return ServiceContext(
        root_dir=tmp_path,
        models_dir=models_dir,
        studies_dir=studies_dir,
        results_dir=tmp_path / "results",
        reports_dir=tmp_path / "report",
    )


def test_worker_recovers_stale_running_run_as_interrupted(tmp_path: Path) -> None:
    ctx = _setup_workspace(tmp_path)
    run_dir = ctx.resolved_results_dir() / "_ci_smoke" / "runs" / "stale_run_1"
    atomic_write_json(
        run_dir / "state.json",
        {
            "study": "_ci_smoke",
            "run_id": "stale_run_1",
            "status": "running",
            "pid": 99999999,  # dead PID
            "tasks_done": 3,
            "tasks_total": 12,
        },
    )
    worker = RunWorkerManager()
    recovered = worker.recover_runs(ctx)
    assert "stale_run_1" in recovered
    state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    assert state["status"] == "interrupted"


def test_get_run_reports_interrupted_when_running_lock_is_free(tmp_path: Path) -> None:
    ctx = _setup_workspace(tmp_path)
    run_dir = ctx.resolved_results_dir() / "_ci_smoke" / "runs" / "free_lock_run"
    atomic_write_json(
        run_dir / "state.json",
        {
            "study": "_ci_smoke",
            "run_id": "free_lock_run",
            "status": "running",
            "tasks_done": 1,
            "tasks_total": 2,
        },
    )
    state = svc_runs.get_run(ctx, "free_lock_run")
    assert state["status"] == "interrupted"


def test_worker_does_not_clobber_state_on_run_lock_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = _setup_workspace(tmp_path)
    run_dir = ctx.resolved_results_dir() / "_ci_smoke" / "runs" / "lock_conflict"
    atomic_write_json(
        run_dir / "state.json",
        {
            "study": "_ci_smoke",
            "run_id": "lock_conflict",
            "status": "queued",
            "tasks_done": 0,
            "tasks_total": 1,
        },
    )
    monkeypatch.setattr(
        "crucible.service.worker.execute_run",
        lambda *args, **kwargs: (_ for _ in ()).throw(RunLockError("Run lock already held")),
    )
    worker = RunWorkerManager()
    worker.start_run(
        ctx,
        RunConfig(
            study_dir=ctx.resolved_studies_dir() / "_ci_smoke",
            models_dir=ctx.resolved_models_dir(),
            results_dir=ctx.resolved_results_dir(),
            run_id="lock_conflict",
        ),
    )
    worker.wait_for_run("lock_conflict")
    state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    assert state["status"] == "queued"


def test_worker_pause_resume_and_cancel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _setup_workspace(tmp_path)
    cfg = MockBackendConfig(model_id="mock-model-a", latency_s=0.03)
    with MockServerThread(cfg) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        worker = RunWorkerManager()
        created = svc_runs.create_run(
            ctx,
            worker,
            study="_ci_smoke",
            run_id="worker_run_1",
        )
        assert created["run_id"] == "worker_run_1"

        paused = svc_runs.pause_run(ctx, worker, "worker_run_1")
        assert paused["status"] in {"running", "paused", "done"}
        worker.wait_for_run("worker_run_1", timeout=10.0)

        state = svc_runs.get_run(ctx, "worker_run_1")
        if state["status"] == "paused":
            svc_runs.resume_run(ctx, worker, "worker_run_1")
            worker.wait_for_run("worker_run_1", timeout=10.0)
            final = svc_runs.get_run(ctx, "worker_run_1")
            assert final["status"] == "done"

        # Pausing a queued run transitions queued -> paused cleanly
        queued_dir = ctx.resolved_results_dir() / "_ci_smoke" / "runs" / "queued_to_pause"
        atomic_write_json(
            queued_dir / "state.json",
            {
                "study": "_ci_smoke",
                "run_id": "queued_to_pause",
                "status": "queued",
                "tasks_done": 0,
                "tasks_total": 4,
            },
        )
        paused_q = svc_runs.pause_run(ctx, worker, "queued_to_pause")
        assert paused_q["status"] == "paused"

        # Cancel a queued/paused run
        run2_dir = ctx.resolved_results_dir() / "_ci_smoke" / "runs" / "run_to_cancel"
        atomic_write_json(
            run2_dir / "state.json",
            {
                "study": "_ci_smoke",
                "run_id": "run_to_cancel",
                "status": "paused",
                "tasks_done": 0,
                "tasks_total": 4,
            },
        )
        cancelled = svc_runs.cancel_run(ctx, worker, "run_to_cancel")
        assert cancelled["status"] == "cancelled"
        with pytest.raises(ServiceError) as exc_info:
            svc_runs.resume_run(ctx, worker, "run_to_cancel")
        assert exc_info.value.status_code == 409


def test_s8_concurrent_sse_event_ids_unique(tmp_path: Path) -> None:
    import threading

    from crucible.service.worker import append_run_event, read_run_events

    run_dir = tmp_path / "runs" / "concurrent_ev"
    run_dir.mkdir(parents=True)

    def _worker() -> None:
        for idx in range(50):
            append_run_event(run_dir, "progress", {"i": idx})

    threads = [threading.Thread(target=_worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    events = read_run_events(run_dir, after_id=0)
    ids = [int(e["id"]) for e in events]
    assert len(ids) == 200
    assert ids == list(range(1, 201))


def _mp_append_events(run_dir_str: str, count: int) -> None:
    from pathlib import Path

    from crucible.service.worker import append_run_event

    run_dir = Path(run_dir_str)
    for idx in range(count):
        append_run_event(run_dir, "progress", {"i": idx})


def test_r3_multiprocess_sse_event_ids_unique(tmp_path: Path) -> None:
    import multiprocessing

    from crucible.service.worker import read_run_events

    run_dir = tmp_path / "runs" / "mp_ev"
    run_dir.mkdir(parents=True)

    ctx_mp = multiprocessing.get_context("spawn")
    procs = [ctx_mp.Process(target=_mp_append_events, args=(str(run_dir), 40)) for _ in range(2)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=15)
        assert p.exitcode == 0

    events = read_run_events(run_dir, after_id=0)
    ids = [int(e["id"]) for e in events]
    assert len(ids) == 80
    assert ids == list(range(1, 81))


def test_preflight_refuses_unsupported_hypothesis_metric_before_any_run(tmp_path: Path) -> None:
    import yaml
    from crucible.service.runs import preflight_run

    ctx = _setup_workspace(tmp_path)
    study_file = ctx.resolved_studies_dir() / "_ci_smoke" / "study.yaml"
    raw = yaml.safe_load(study_file.read_text(encoding="utf-8"))
    labels = list(raw["models"])
    raw["hypotheses"] = [
        {
            "id": "H9",
            "text": "time to first token",
            "check": {"metric": "ttft_s", "compare": labels[:2], "expect": "<="},
        }
    ]
    study_file.write_text(yaml.safe_dump(raw), encoding="utf-8")
    result = preflight_run(ctx, study="_ci_smoke")
    assert result["ok"] is False
    config = next(check for check in result["checks"] if check["name"] == "config_valid")
    assert config["status"] == "fail"
    assert "'ttft_s' is not supported by the analysis engine" in config["detail"]
    assert not (ctx.resolved_results_dir() / "_ci_smoke").exists()


def test_analysis_of_a_study_with_an_unsupported_metric_is_a_422(tmp_path: Path) -> None:
    import pytest
    import yaml
    from crucible.service import ServiceError
    from crucible.service.analysis import get_analysis

    ctx = _setup_workspace(tmp_path)
    study_file = ctx.resolved_studies_dir() / "_ci_smoke" / "study.yaml"
    raw = yaml.safe_load(study_file.read_text(encoding="utf-8"))
    labels = list(raw["models"])
    raw["hypotheses"] = [
        {
            "id": "H9",
            "text": "older study saved before the metric check",
            "check": {"metric": "ttft_s", "compare": labels[:2], "expect": "<="},
        }
    ]
    study_file.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ServiceError) as caught:
        get_analysis(ctx, "_ci_smoke")
    assert caught.value.status_code == 422
    assert "'ttft_s' is not supported by the analysis engine" in str(caught.value)


def test_missing_model_of_an_existing_study_is_a_422_and_a_missing_study_a_404(
    tmp_path: Path,
) -> None:
    import pytest
    from crucible.service import ServiceError
    from crucible.service.analysis import get_analysis

    ctx = _setup_workspace(tmp_path)
    (ctx.resolved_models_dir() / "_mock-b.yaml").unlink()
    with pytest.raises(ServiceError) as caught:
        get_analysis(ctx, "_ci_smoke")
    # The diagnostic says "not found", but the study exists: an input error, not a 404.
    assert "not found" in str(caught.value)
    assert caught.value.status_code == 422
    (ctx.resolved_studies_dir() / "_ghost").mkdir()
    with pytest.raises(ServiceError) as missing:
        get_analysis(ctx, "_ghost")
    assert missing.value.status_code == 404


def test_malformed_study_or_model_yaml_is_a_422_without_source_text(tmp_path: Path) -> None:
    import pytest
    from crucible.service import ServiceError
    from crucible.service.analysis import get_analysis

    secret = "sk-not-a-real-secret-0123456789"
    ctx = _setup_workspace(tmp_path)
    model = ctx.resolved_models_dir() / "_mock-b.yaml"
    model.write_text(f"id: _mock-b\napi_key: [{secret}\n", encoding="utf-8")
    with pytest.raises(ServiceError) as caught:
        get_analysis(ctx, "_ci_smoke")
    assert caught.value.status_code == 422
    assert "invalid YAML syntax" in str(caught.value)
    assert secret not in str(caught.value)
    assert secret not in repr(caught.value.__cause__)
    study = ctx.resolved_studies_dir() / "_ci_smoke" / "study.yaml"
    study.write_text(f"name: _ci_smoke\nnotes: {{{secret}\n", encoding="utf-8")
    with pytest.raises(ServiceError) as broken:
        get_analysis(ctx, "_ci_smoke")
    assert broken.value.status_code == 422
    assert "invalid YAML syntax" in str(broken.value)
    assert secret not in str(broken.value)


def test_a_model_alias_is_validated_against_the_referenced_id(tmp_path: Path) -> None:
    import pytest
    from crucible.service import ServiceError
    from crucible.service.analysis import get_analysis

    ctx = _setup_workspace(tmp_path)
    models = ctx.resolved_models_dir()
    # _mock-b.yaml becomes an in-root alias of _mock-a.yaml (whose id is _mock-a).
    (models / "_mock-b.yaml").unlink()
    (models / "_mock-b.yaml").symlink_to("_mock-a.yaml")
    with pytest.raises(ServiceError) as caught:
        get_analysis(ctx, "_ci_smoke")
    assert caught.value.status_code == 422
    assert "_mock-b" in str(caught.value)
