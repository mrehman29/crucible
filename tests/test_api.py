"""Tests for all Crucible Service API endpoints, SSE replay, and path containment."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml
from crucible.api.app import create_app
from crucible.mock_backend import MockBackendConfig, MockServerThread
from crucible.runner import atomic_write_json
from crucible.service import ServiceContext
from crucible.service.worker import RunWorkerManager, append_run_event
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_client(tmp_path: Path) -> tuple[TestClient, ServiceContext, RunWorkerManager]:
    models_dir = tmp_path / "models"
    studies_dir = tmp_path / "studies"
    shutil.copytree(REPO_ROOT / "models", models_dir)
    shutil.copytree(REPO_ROOT / "studies", studies_dir)
    ctx = ServiceContext(
        root_dir=tmp_path,
        models_dir=models_dir,
        studies_dir=studies_dir,
        results_dir=tmp_path / "results",
        reports_dir=tmp_path / "report",
    )
    worker = RunWorkerManager()
    app = create_app(
        ctx=ctx,
        worker=worker,
        allowed_hosts=["127.0.0.1", "localhost", "::1", "[::1]", "testserver"],
    )
    return TestClient(app), ctx, worker


def test_health_env_and_placeholder_ui(tmp_path: Path) -> None:
    client, _, _ = _make_client(tmp_path)
    r_ui = client.get("/")
    assert r_ui.status_code == 200
    assert "Crucible Console" in r_ui.text

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    r_env = client.get("/api/env")
    assert r_env.status_code == 200
    assert "hosts" in r_env.json()
    assert "env_vars" in r_env.json()

    r_check = client.post("/api/env/check")
    assert r_check.status_code == 200


def test_models_crud_dry_run_and_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client, ctx, _ = _make_client(tmp_path)
    r_list = client.get("/api/models")
    assert r_list.status_code == 200
    assert len(r_list.json()["items"]) >= 2

    r_get = client.get("/api/models/_mock-a")
    assert r_get.status_code == 200
    assert "_ci_smoke" in r_get.json()["used_in"]

    raw_a = yaml.safe_load((ctx.resolved_models_dir() / "_mock-a.yaml").read_text())
    raw_a["id"] = "_mock-c"
    r_dry = client.post("/api/models?dry_run=true", json=raw_a)
    assert r_dry.status_code == 200
    assert r_dry.json()["valid"] is True
    assert not (ctx.resolved_models_dir() / "_mock-c.yaml").exists()

    r_create = client.post("/api/models", json=raw_a)
    assert r_create.status_code == 200
    r_dup = client.post("/api/models", json=raw_a)
    assert r_dup.status_code == 409

    with MockServerThread(MockBackendConfig(model_id="mock-model-a")) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        r_chk = client.post("/api/models/_mock-a/check")
        assert r_chk.status_code == 200
        body = r_chk.json()
        assert body["passed"] is True
        names = {c["name"] for c in body["checks"]}
        assert {
            "endpoint_reachable",
            "model_loaded",
            "context_length",
            "thinking_toggle",
            "fingerprint",
        } <= names


def test_studies_crud_and_validate(tmp_path: Path) -> None:
    client, _, _ = _make_client(tmp_path)
    assert client.get("/api/studies").status_code == 200
    assert client.get("/api/studies/_ci_smoke").status_code == 200
    r_val = client.post("/api/studies/_ci_smoke/validate")
    assert r_val.status_code == 200
    assert r_val.json()["valid"] is True

    r_new = client.post("/api/studies", json={"name": "my-study", "from_study": "_template"})
    assert r_new.status_code == 200
    assert r_new.json()["study"]["name"] == "my-study"

    # F-01: reject traversal, absolute paths, and invalid study names before fs ops
    for bad_name in ("../escape", "/tmp/evil", "Bad Name!"):
        r_bad = client.post("/api/studies", json={"name": bad_name, "from_study": "_template"})
        assert r_bad.status_code in {403, 422}
    for bad_from in ("../models", "/etc", "bad/name"):
        r_bad_from = client.post("/api/studies", json={"name": "ok-name", "from_study": bad_from})
        assert r_bad_from.status_code in {403, 422}


def test_report_rejects_traversal_without_server_error(tmp_path: Path) -> None:
    client, _, _ = _make_client(tmp_path)
    response = client.post("/api/reports/%2E%2E")
    assert response.status_code in {403, 422}


def test_api_results_never_exposes_private_seed_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from crucible.runner import RunConfig, execute_run
    from crucible.security import hash_private_seed

    monkeypatch.setenv("CRUCIBLE_PRIVATE_SEEDS", "777")
    monkeypatch.setenv("CRUCIBLE_SEED_HMAC_KEY", "api-test-hmac-key")
    client, ctx, _ = _make_client(tmp_path)

    study_dir = ctx.resolved_studies_dir() / "priv_api"
    study_dir.mkdir(parents=True)
    (study_dir / "study.yaml").write_text(
        """
name: priv_api
title: Private API Test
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
    full_digest, masked = hash_private_seed("priv_api", 777)
    with MockServerThread(MockBackendConfig(model_id="mock-model-a")) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        execute_run(
            RunConfig(
                study_dir=study_dir,
                models_dir=ctx.resolved_models_dir(),
                results_dir=ctx.resolved_results_dir(),
                run_id="priv_api_run",
                seed_set="private",
                client_retry_delays=(0.01,),
            )
        )
    r_res = client.get("/api/results?study=priv_api&run_id=priv_api_run")
    assert r_res.status_code == 200
    assert full_digest not in r_res.text
    assert "seed_key" not in r_res.text
    for item in r_res.json()["items"]:
        assert item["seed"] == masked
        assert item["content_masked"] is True
        assert "seed_key" not in item["meta"]

    # F-02: GET /api/outputs/<study>/runs/<run_id>/seed_index.json must be rejected
    r_seed_idx = client.get("/api/outputs/priv_api/runs/priv_api_run/seed_index.json")
    assert r_seed_idx.status_code in {403, 404}
    assert full_digest not in r_seed_idx.text


def test_runs_preflight_sse_replay_results_outputs_analysis_and_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, ctx, worker = _make_client(tmp_path)
    with MockServerThread(MockBackendConfig(model_id="mock-model-a")) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        r_pf = client.post("/api/runs/preflight", json={"study": "_ci_smoke"})
        assert r_pf.status_code == 200
        assert r_pf.json()["ok"] is True

        r_run = client.post("/api/runs", json={"study": "_ci_smoke", "run_id": "api_run_1"})
        assert r_run.status_code == 200
        worker.wait_for_run("api_run_1", timeout=15.0)

        r_get = client.get("/api/runs/api_run_1")
        assert r_get.status_code == 200
        assert r_get.json()["status"] == "done"
        assert r_get.json()["tasks_done"] == 12

        # SSE Last-Event-ID replay
        r_sse_all = client.get("/api/runs/api_run_1/events")
        assert r_sse_all.status_code == 200
        assert "id: 1\n" in r_sse_all.text

        r_sse_tail = client.get("/api/runs/api_run_1/events", headers={"Last-Event-ID": "5"})
        assert r_sse_tail.status_code == 200
        assert "id: 1\n" not in r_sse_tail.text
        assert "id: 6\n" in r_sse_tail.text

        # Results query
        r_res = client.get("/api/results?study=_ci_smoke&run_id=api_run_1&limit=5")
        assert r_res.status_code == 200
        res_body = r_res.json()
        assert res_body["total"] == 12
        assert len(res_body["items"]) == 5
        assert res_body["next_cursor"] == 5

        # Output inspection + path containment
        first_ref = res_body["items"][0]["output_ref"]
        r_out = client.get(f"/api/outputs/{first_ref}")
        assert r_out.status_code == 200
        assert "final_answer" in r_out.json()

        # Path traversal & symlink escape must return 403/404
        outside = tmp_path / "secret.txt"
        outside.write_text("do-not-leak")
        symlink = ctx.resolved_results_dir() / "escape.json"
        symlink.parent.mkdir(parents=True, exist_ok=True)
        symlink.symlink_to(outside)

        assert client.get("/api/outputs/../../secret.txt").status_code in {403, 404}
        assert client.get("/api/outputs/%2Fetc%2Fpasswd").status_code in {403, 404}
        assert client.get("/api/outputs/escape.json").status_code in {403, 404}

        # Private-seed output returns 403 {masked: true}
        priv_out = ctx.resolved_results_dir() / "_ci_smoke" / "outputs" / "api_run_1" / "priv.json"
        atomic_write_json(priv_out, {"seed_set": "private", "content_masked": True})
        r_priv = client.get("/api/outputs/_ci_smoke/outputs/api_run_1/priv.json")
        assert r_priv.status_code == 403
        assert r_priv.json() == {"masked": True}

        # Analysis & charts
        r_ana = client.get("/api/analysis/_ci_smoke?run_id=api_run_1")
        assert r_ana.status_code == 200
        assert r_ana.json()["total_results"] == 12
        assert client.get("/api/analysis/_ci_smoke/charts.zip").status_code == 200

        # Reports
        assert client.get("/api/reports/templates").status_code == 200
        r_rep = client.post("/api/reports/_ci_smoke", json={"run_id": "api_run_1"})
        assert r_rep.status_code == 200
        file_rel = r_rep.json()["file"]
        r_rep_get = client.get(f"/api/reports/_ci_smoke/{file_rel}")
        assert r_rep_get.status_code == 200
        assert "Crucible Report: _ci_smoke" in r_rep_get.text


def test_operator_continue_409_and_200(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client, ctx, worker = _make_client(tmp_path)
    run_dir = ctx.resolved_results_dir() / "_ci_smoke" / "runs" / "op_run"
    atomic_write_json(
        run_dir / "state.json",
        {
            "study": "_ci_smoke",
            "run_id": "op_run",
            "status": "done",
            "tasks_done": 1,
            "tasks_total": 1,
        },
    )
    r_bad = client.post("/api/runs/op_run/operator/p1/continue")
    assert r_bad.status_code == 409

    with MockServerThread(MockBackendConfig(model_id="mock-model-a")) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        atomic_write_json(
            run_dir / "state.json",
            {
                "study": "_ci_smoke",
                "run_id": "op_run",
                "status": "paused",
                "sub_state": "waiting_operator",
                "prompt": {
                    "prompt_id": "p1",
                    "model_id": "_mock-a",
                    "server_model_key": "mock-model-a",
                },
                "tasks_done": 0,
                "tasks_total": 12,
            },
        )
        append_run_event(run_dir, "operator_prompt", {"prompt_id": "p1"})
        r_ok = client.post("/api/runs/op_run/operator/p1/continue")
        assert r_ok.status_code == 200
        worker.wait_for_run("op_run", timeout=15.0)
        assert client.get("/api/runs/op_run").json()["status"] == "done"


def test_b1_env_expansion_rejected_and_secrets_never_leaked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CRUCIBLE_SEED_HMAC_KEY", "TOP-SECRET-HMAC")
    monkeypatch.setenv("CRUCIBLE_PRIVATE_SEEDS", "424242,777")
    monkeypatch.setenv("MY_API_KEY", "sk-real-secret")
    client, ctx, _ = _make_client(tmp_path)

    raw_a = yaml.safe_load((ctx.resolved_models_dir() / "_mock-a.yaml").read_text())
    raw_a["id"] = "leak-model"
    raw_a["display_name"] = "${CRUCIBLE_SEED_HMAC_KEY}"
    raw_a["serving"]["api_key_env"] = "MY_API_KEY"
    r_bad = client.post("/api/models", json=raw_a)
    assert r_bad.status_code == 422
    assert "TOP-SECRET-HMAC" not in r_bad.text

    r_dry = client.post("/api/models?dry_run=true", json=raw_a)
    assert r_dry.status_code == 200
    assert r_dry.json()["valid"] is False
    assert any(e["code"] == "env_ref_not_allowed" for e in r_dry.json()["errors"])
    assert "TOP-SECRET-HMAC" not in r_dry.text

    r_env = client.get("/api/env")
    assert r_env.status_code == 200
    assert "TOP-SECRET-HMAC" not in r_env.text
    assert "424242" not in r_env.text
    assert "sk-real-secret" not in r_env.text


def test_b2_write_path_traversal_rejected(tmp_path: Path) -> None:
    client, _, _ = _make_client(tmp_path)
    r_run1 = client.post("/api/runs", json={"study": "_ci_smoke", "run_id": "../../escape"})
    assert r_run1.status_code == 422
    r_run2 = client.post("/api/runs", json={"study": "../../escape", "run_id": "ok_run"})
    assert r_run2.status_code in {403, 422}
    r_rep1 = client.post("/api/reports/_ci_smoke", json={"template": "../../escape"})
    assert r_rep1.status_code == 422
    r_rep2 = client.post("/api/reports/_ci_smoke", json={"run_id": "../../escape"})
    assert r_rep2.status_code == 422


def test_s11_host_and_origin_guards(tmp_path: Path) -> None:
    client, _, _ = _make_client(tmp_path)
    r_host = client.get("/api/health", headers={"Host": "evil.example.com"})
    assert r_host.status_code == 400
    r_origin = client.post(
        "/api/studies/_ci_smoke/validate",
        headers={"Origin": "https://evil.example.com"},
    )
    assert r_origin.status_code == 403


def test_b3_operator_prompt_two_models_continue_409_then_200(tmp_path: Path) -> None:
    from crucible.runner import RunConfig, execute_run

    client, ctx, worker = _make_client(tmp_path)
    with (
        MockServerThread(MockBackendConfig(model_id="mock-model-a")) as srv_a,
        MockServerThread(MockBackendConfig(model_id="wrong-model")) as srv_b,
    ):
        m_a_path = ctx.resolved_models_dir() / "_mock-a.yaml"
        m_a_data = yaml.safe_load(m_a_path.read_text())
        m_a_data["serving"]["endpoint"] = srv_a.base_url
        m_a_path.write_text(yaml.safe_dump(m_a_data, sort_keys=False))

        m_b_path = ctx.resolved_models_dir() / "_mock-b.yaml"
        m_b_data = yaml.safe_load(m_b_path.read_text())
        m_b_data["serving"]["endpoint"] = srv_b.base_url
        m_b_data["serving"]["server_model_key"] = "mock-model-b"
        m_b_path.write_text(yaml.safe_dump(m_b_data, sort_keys=False))

        summary = execute_run(
            RunConfig(
                study_dir=ctx.resolved_studies_dir() / "_ci_smoke",
                models_dir=ctx.resolved_models_dir(),
                results_dir=ctx.resolved_results_dir(),
                run_id="op_two_srv",
                client_retry_delays=(0.01,),
            )
        )
        assert summary.status == "paused"
        state = client.get("/api/runs/op_two_srv").json()
        assert state["sub_state"] == "waiting_operator"
        prompt_id = state["prompt"]["prompt_id"]

        r_409 = client.post(f"/api/runs/op_two_srv/operator/{prompt_id}/continue")
        assert r_409.status_code == 409

        with MockServerThread(MockBackendConfig(model_id="mock-model-b")) as srv_b_ok:
            m_b_data["serving"]["endpoint"] = srv_b_ok.base_url
            m_b_path.write_text(yaml.safe_dump(m_b_data, sort_keys=False))
            r_200 = client.post(f"/api/runs/op_two_srv/operator/{prompt_id}/continue")
            assert r_200.status_code == 200
            worker.wait_for_run("op_two_srv", timeout=15.0)
            assert client.get("/api/runs/op_two_srv").json()["status"] == "done"


def test_r1_r2_single_endpoint_two_models_preflight_and_operator_swap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1 + R2: 2 models on 1 verify-only endpoint -> preflight ok with operator_steps ->
    run pauses at waiting_operator -> swap server model -> POST continue -> 200 -> done.
    """
    client, ctx, worker = _make_client(tmp_path)
    with MockServerThread(MockBackendConfig(model_id="mock-model-a")) as srv:
        # Both _mock-a (mock-model-a) and _mock-b (mock-model-b) share the same endpoint
        for mid, skey in (("_mock-a", "mock-model-a"), ("_mock-b", "mock-model-b")):
            p = ctx.resolved_models_dir() / f"{mid}.yaml"
            data = yaml.safe_load(p.read_text())
            data["serving"]["endpoint"] = srv.base_url
            data["serving"]["server_model_key"] = skey
            p.write_text(yaml.safe_dump(data, sort_keys=False))

        # R2: preflight must pass (ok=True) with operator_steps for _mock-b (pending)
        r_pf = client.post("/api/runs/preflight", json={"study": "_ci_smoke"})
        assert r_pf.status_code == 200
        pf = r_pf.json()
        assert pf["ok"] is True
        assert any("mock-model-b" in step for step in pf["operator_steps"])

        # Start run -> 200; finishes _mock-a, then hits waiting_operator on _mock-b
        r_run = client.post(
            "/api/runs",
            json={"study": "_ci_smoke", "run_id": "single_ep_swap"},
        )
        assert r_run.status_code == 200
        worker.wait_for_run("single_ep_swap", timeout=15.0)

        state = client.get("/api/runs/single_ep_swap").json()
        assert state["status"] == "paused"
        assert state["sub_state"] == "waiting_operator"
        prompt_id = state["prompt"]["prompt_id"]
        assert state["prompt"]["model_id"] == "_mock-b"

        # Swap the single mock server's loaded model to mock-model-b
        srv.app.state.mock_config.model_id = "mock-model-b"

        # R1: continue must re-verify _mock-b (200) without tripping on _mock-a's prior fingerprint
        r_cont = client.post(f"/api/runs/single_ep_swap/operator/{prompt_id}/continue")
        assert r_cont.status_code == 200
        worker.wait_for_run("single_ep_swap", timeout=15.0)

        final = client.get("/api/runs/single_ep_swap").json()
        assert final["status"] == "done"
        assert final["tasks_done"] == 12


def test_hosts_yaml_loaded_in_env(tmp_path: Path) -> None:
    client, ctx, _ = _make_client(tmp_path)
    (ctx.root_dir / "hosts.yaml").write_text(
        "hosts:\n  - name: custom-host\n    endpoint: http://127.0.0.1:8091/v1\n"
        "    backend: openai_compat\n",
        encoding="utf-8",
    )
    r_env = client.get("/api/env")
    assert r_env.status_code == 200
    names = {h["name"] for h in r_env.json()["hosts"]}
    assert "custom-host" in names


def test_d1_resume_drift_check_returns_409_unless_forced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time as _time

    client, ctx, worker = _make_client(tmp_path)
    with MockServerThread(MockBackendConfig(model_id="mock-model-a", latency_s=0.05)) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        monkeypatch.setenv("CRUCIBLE_GPU_LOCK", str(tmp_path / "gpu.lock"))
        r_run = client.post(
            "/api/runs",
            json={"study": "_ci_smoke", "run_id": "drift_run"},
        )
        assert r_run.status_code == 200
        # Wait briefly until at least 1 task completes so model_fingerprints is populated
        deadline = _time.monotonic() + 5.0
        while _time.monotonic() < deadline:
            cur = client.get("/api/runs/drift_run").json()
            if cur["tasks_done"] >= 1:
                break
            _time.sleep(0.02)

        client.post("/api/runs/drift_run/pause")
        worker.wait_for_run("drift_run", timeout=10.0)
        assert client.get("/api/runs/drift_run").json()["status"] == "paused"

        # Mutate _mock-a artifact.sha256 to trigger fingerprint drift
        m_a_path = ctx.resolved_models_dir() / "_mock-a.yaml"
        m_a_data = yaml.safe_load(m_a_path.read_text())
        m_a_data["artifact"]["sha256"] = "a" * 64
        m_a_path.write_text(yaml.safe_dump(m_a_data, sort_keys=False))

        r_409 = client.post("/api/runs/drift_run/resume", json={})
        assert r_409.status_code == 409

        r_200 = client.post("/api/runs/drift_run/resume", json={"force": True})
        assert r_200.status_code == 200
        worker.wait_for_run("drift_run", timeout=15.0)
        assert client.get("/api/runs/drift_run").json()["status"] == "done"


def test_d2_managed_backend_preflight_and_run_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, ctx, worker = _make_client(tmp_path)
    for mid in ("_mock-a", "_mock-b"):
        p = ctx.resolved_models_dir() / f"{mid}.yaml"
        data = yaml.safe_load(p.read_text())
        data["serving"]["backend"] = "llamacpp"
        data["serving"]["endpoint"] = "http://127.0.0.1:18099/v1"
        p.write_text(yaml.safe_dump(data, sort_keys=False))

    monkeypatch.setattr(
        "shutil.which",
        lambda name: "/usr/bin/llama-server" if name == "llama-server" else None,
    )
    r_pf = client.post("/api/runs/preflight", json={"study": "_ci_smoke"})
    assert r_pf.status_code == 200
    pf = r_pf.json()
    assert pf["ok"] is True
    loaded_chk = next(c for c in pf["checks"] if c["name"] == "model_loaded")
    assert "pending (managed)" in loaded_chk["detail"]

    # Avoid spawning an actual llama-server binary in the background thread
    monkeypatch.setattr(worker, "start_run", lambda _ctx, _cfg: None)
    r_run = client.post(
        "/api/runs",
        json={"study": "_ci_smoke", "run_id": "managed_run"},
    )
    assert r_run.status_code == 200


def test_create_existing_run_id_requires_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, worker = _make_client(tmp_path)
    monkeypatch.setattr(worker, "start_run", lambda _ctx, _cfg: None)
    with MockServerThread(MockBackendConfig(model_id="mock-model-a")) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        first = client.post("/api/runs", json={"study": "_ci_smoke", "run_id": "duplicate_run"})
        assert first.status_code == 200
        second = client.post("/api/runs", json={"study": "_ci_smoke", "run_id": "duplicate_run"})
        assert second.status_code == 409


def test_readme_minimal_backend_preflight_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from crucible.backends.base import LoadedInfo
    from crucible.registry import _BACKENDS

    class MinimalBackend:
        def prepare(self, model):
            return None

        def verify(self, model):
            return LoadedInfo(
                model_key=model.serving.server_model_key,
                loaded_ctx=model.serving.ctx_len,
                engine="minimal",
            )

        def env_info(self):
            return {"backend": "minimal", "engine": "minimal"}

        def teardown(self, model):
            return None

    monkeypatch.setitem(_BACKENDS, "minimal", MinimalBackend)
    client, ctx, _ = _make_client(tmp_path)
    with MockServerThread(MockBackendConfig(model_id="mock-model-a")) as srv:
        for model_id in ("_mock-a", "_mock-b"):
            path = ctx.resolved_models_dir() / f"{model_id}.yaml"
            data = yaml.safe_load(path.read_text())
            data["serving"]["backend"] = "minimal"
            data["serving"]["endpoint"] = srv.base_url
            path.write_text(yaml.safe_dump(data, sort_keys=False))
        response = client.post("/api/runs/preflight", json={"study": "_ci_smoke"})
        assert response.status_code == 200


def test_runner_preserves_model_and_suite_labels_and_graders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from crucible.registry import register_suite
    from crucible.runner import RunConfig, execute_run
    from crucible.schema import Completion, Grade, Task

    @register_suite("_label_suite_a")
    class _LabelSuiteA:
        name = "_label_suite_a"

        def generate(self, seed: int, n: int, options: dict) -> list[Task]:
            return [Task(task_id="a", suite=self.name, seed_set="public", seed=seed, prompt="1")]

        def build_messages(self, task: Task) -> dict:
            return {"messages": [{"role": "user", "content": task.prompt}]}

        def grade(self, task: Task, completion: Completion) -> Grade:
            return Grade(score=1.0, passed=True, detail={"grader": self.name})

    @register_suite("_label_suite_b")
    class _LabelSuiteB(_LabelSuiteA):
        name = "_label_suite_b"

        def generate(self, seed: int, n: int, options: dict) -> list[Task]:
            return [Task(task_id="b", suite=self.name, seed_set="public", seed=seed, prompt="2")]

        def grade(self, task: Task, completion: Completion) -> Grade:
            return Grade(score=0.5, passed=False, detail={"grader": self.name})

    _client, ctx, _ = _make_client(tmp_path)
    with (
        MockServerThread(MockBackendConfig(model_id="mock-model-a")) as server_a,
        MockServerThread(MockBackendConfig(model_id="mock-model-b")) as server_b,
    ):
        for model_id, endpoint, server_key in (
            ("_mock-a", server_a.base_url, "mock-model-a"),
            ("_mock-b", server_b.base_url, "mock-model-b"),
        ):
            path = ctx.resolved_models_dir() / f"{model_id}.yaml"
            data = yaml.safe_load(path.read_text())
            data["serving"]["backend"] = "openai_compat"
            data["serving"]["endpoint"] = endpoint
            data["serving"]["server_model_key"] = server_key
            path.write_text(yaml.safe_dump(data, sort_keys=False))
        study_dir = ctx.resolved_studies_dir() / "label_study"
        study_dir.mkdir()
        (study_dir / "study.yaml").write_text(
            """
name: label_study
title: Label study
models:
  A: _mock-a
  B: _mock-b
thinking_modes: [off]
suites: [_label_suite_a, _label_suite_b]
seeds:
  public: [1]
""",
            encoding="utf-8",
        )
        summary = execute_run(
            RunConfig(
                study_dir=study_dir,
                models_dir=ctx.resolved_models_dir(),
                results_dir=ctx.resolved_results_dir(),
                run_id="label_run",
                client_retry_delays=(0.01,),
            )
        )
        assert summary.status == "done"
        records = [
            yaml.safe_load(line)
            for line in (summary.jsonl_path).read_text(encoding="utf-8").splitlines()
        ]
        assert {(r["model_label"], r["suite"], r["score"]) for r in records} == {
            ("A", "_label_suite_a", 1.0),
            ("A", "_label_suite_b", 0.5),
            ("B", "_label_suite_a", 1.0),
            ("B", "_label_suite_b", 0.5),
        }


def _patch_managed_llamacpp(monkeypatch: pytest.MonkeyPatch) -> None:
    from crucible.backends.base import LoadedInfo
    from crucible.backends.llamacpp import LlamaCppBackend

    monkeypatch.setattr(LlamaCppBackend, "prepare", lambda self, model: None)
    monkeypatch.setattr(LlamaCppBackend, "teardown", lambda self, model: None)
    monkeypatch.setattr(
        LlamaCppBackend,
        "verify",
        lambda self, model: LoadedInfo(
            model_key=model.serving.server_model_key,
            loaded_ctx=model.serving.ctx_len,
            fingerprint_sha256=model.artifact.sha256,
            engine="llama.cpp",
        ),
    )


def test_managed_run_can_pause_and_resume_without_precheck(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time as _time

    client, ctx, worker = _make_client(tmp_path)
    _patch_managed_llamacpp(monkeypatch)
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/llama-server")
    with MockServerThread(MockBackendConfig(model_id="mock-model-a", latency_s=0.05)) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        monkeypatch.setenv("CRUCIBLE_GPU_LOCK", str(tmp_path / "gpu.lock"))
        model_path = ctx.resolved_models_dir() / "_mock-a.yaml"
        model_data = yaml.safe_load(model_path.read_text())
        model_data["serving"]["backend"] = "llamacpp"
        model_data["serving"]["endpoint"] = srv.base_url
        model_path.write_text(yaml.safe_dump(model_data, sort_keys=False))

        r_run = client.post("/api/runs", json={"study": "_ci_smoke", "run_id": "managed_resume"})
        assert r_run.status_code == 200
        deadline = _time.monotonic() + 5.0
        while _time.monotonic() < deadline:
            if client.get("/api/runs/managed_resume").json()["tasks_done"] >= 1:
                break
            _time.sleep(0.02)
        assert client.post("/api/runs/managed_resume/pause").status_code == 200
        worker.wait_for_run("managed_resume", timeout=10.0)
        assert client.get("/api/runs/managed_resume").json()["status"] == "paused"

        resumed = client.post("/api/runs/managed_resume/resume", json={})
        assert resumed.status_code == 200
        assert resumed.json()["status"] in {"queued", "running", "done"}
        worker.wait_for_run("managed_resume", timeout=15.0)
        final = client.get("/api/runs/managed_resume").json()
        assert final["status"] == "done"
        events = client.get("/api/runs/managed_resume/events").text
        assert '"status": "done"' in events


def test_managed_resume_persists_artifact_drift_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time as _time

    client, ctx, worker = _make_client(tmp_path)
    _patch_managed_llamacpp(monkeypatch)
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/llama-server")
    with MockServerThread(MockBackendConfig(model_id="mock-model-a", latency_s=0.05)) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        model_path = ctx.resolved_models_dir() / "_mock-a.yaml"
        model_data = yaml.safe_load(model_path.read_text())
        model_data["serving"]["backend"] = "llamacpp"
        model_data["serving"]["endpoint"] = srv.base_url
        model_path.write_text(yaml.safe_dump(model_data, sort_keys=False))

        assert (
            client.post(
                "/api/runs", json={"study": "_ci_smoke", "run_id": "managed_drift"}
            ).status_code
            == 200
        )
        deadline = _time.monotonic() + 5.0
        while _time.monotonic() < deadline:
            if client.get("/api/runs/managed_drift").json()["tasks_done"] >= 1:
                break
            _time.sleep(0.02)
        assert client.post("/api/runs/managed_drift/pause").status_code == 200
        worker.wait_for_run("managed_drift", timeout=10.0)

        model_data["artifact"]["sha256"] = "b" * 64
        model_path.write_text(yaml.safe_dump(model_data, sort_keys=False))
        resumed = client.post("/api/runs/managed_drift/resume", json={})
        assert resumed.status_code == 200
        worker.wait_for_run("managed_drift", timeout=15.0)
        final = client.get("/api/runs/managed_drift").json()
        assert final["status"] == "failed"
        assert "drift" in final["error"].lower()
        forced = client.post("/api/runs/managed_drift/resume", json={"force": True})
        assert forced.status_code == 200
        worker.wait_for_run("managed_drift", timeout=15.0)
        assert client.get("/api/runs/managed_drift").json()["status"] == "done"


@pytest.mark.parametrize("serving", ["wrong", ["endpoint"], 7])
def test_malformed_serving_is_a_validation_result_over_the_api(
    tmp_path: Path, serving: object
) -> None:
    client, ctx, _ = _make_client(tmp_path)
    raw = yaml.safe_load((ctx.resolved_models_dir() / "_mock-a.yaml").read_text())
    original = (ctx.resolved_models_dir() / "_mock-a.yaml").read_bytes()
    bad = {**raw, "id": "_mock-c", "serving": serving}
    r_dry = client.post("/api/models?dry_run=true", json=bad)
    assert r_dry.status_code == 200
    assert r_dry.json()["valid"] is False
    assert any("serving" in e["path"] for e in r_dry.json()["errors"])
    r_create = client.post("/api/models", json=bad)
    assert r_create.status_code == 422
    assert not (ctx.resolved_models_dir() / "_mock-c.yaml").exists()
    r_update = client.put("/api/models/_mock-a", json={**raw, "serving": serving})
    assert r_update.status_code == 422
    assert (ctx.resolved_models_dir() / "_mock-a.yaml").read_bytes() == original
    # YAML form too.
    r_yaml = client.post(
        "/api/models?dry_run=true", json={"yaml": yaml.safe_dump({**bad, "serving": serving})}
    )
    assert r_yaml.status_code == 200 and r_yaml.json()["valid"] is False


def test_results_api_strips_known_private_seed_meta_and_keeps_public_meta(
    tmp_path: Path,
) -> None:
    """Defensive redaction of supplied records: the named private seed identity keys are
    dropped from every results response; other metadata is returned unchanged (this is a
    named-key redaction, not a scrub of arbitrary secrets)."""
    import json as _json

    from crucible.security import PRIVATE_SEED_META_KEYS
    from crucible.service.results import query_results

    client, ctx, _ = _make_client(tmp_path)
    raw = ctx.resolved_results_dir() / "_ci_smoke/raw/canary/results.jsonl"
    raw.parent.mkdir(parents=True)
    base = {
        "study": "_ci_smoke",
        "run_id": "canary",
        "suite": "_smoke_math",
        "task_id": "smoke-math-0000",
        "model_id": "_mock-a",
        "model_label": "A",
        "thinking": False,
        "score": 1.0,
        "passed": True,
    }
    private = {
        **base,
        "seed_set": "private",
        "seed": "#abcd…ef",
        "content_masked": True,
        "output_ref": "outputs/canary/p.json",
        "meta": {
            "seed_key": "FULL_PRIVATE_ID_CANARY",
            "private_seed": "PRIVATE_SEED_CANARY",
            "bucket": "4096",
            "note": "public-note",
        },
    }
    public = {
        **base,
        "seed_set": "public",
        "seed": 1,
        "output_ref": "outputs/canary/q.json",
        "meta": {"private_seed": "PUBLIC_RECORD_CANARY", "bucket": "8192"},
    }
    raw.write_text(
        "\n".join(_json.dumps(r, ensure_ascii=False) for r in (private, public)) + "\n",
        encoding="utf-8",
    )
    canaries = ("FULL_PRIVATE_ID_CANARY", "PRIVATE_SEED_CANARY", "PUBLIC_RECORD_CANARY")
    direct = query_results(ctx, study="_ci_smoke", run_id="canary")
    by_set = {item["seed_set"]: item for item in direct["items"]}
    assert set(by_set) == {"private", "public"}
    assert by_set["private"]["meta"] == {"bucket": "4096", "note": "public-note"}
    assert by_set["public"]["meta"] == {"bucket": "8192"}
    assert by_set["private"]["seed"] == "#abcd…ef"  # the masked display is public
    for item in direct["items"]:
        assert not set(PRIVATE_SEED_META_KEYS) & set(item["meta"])
    for query in (
        "/api/results?study=_ci_smoke&run_id=canary",
        "/api/results?study=_ci_smoke&seed_set=private",
        "/api/results?study=_ci_smoke&bucket=4096",
    ):
        response = client.get(query)
        assert response.status_code == 200, query
        assert response.json()["items"], query
        assert not any(canary in response.text for canary in canaries), query
        assert "public-note" in response.text or "bucket=4096" not in query


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("inputs_fingerprint", "not-a-sha256"),
        ("analysis_version", None),
        ("analysis_version", []),
        ("requested_scope", {"kind": "run"}),
    ],
)
def test_report_endpoint_refuses_malformed_provenance_with_409_and_writes_nothing(
    tmp_path: Path, field: str, value: object
) -> None:
    """C02/C04 over HTTP, on a scratch root (never the repository's results)."""
    import json

    from analysis.tests.conftest import result, write_jsonl

    client, ctx, _ = _make_client(tmp_path)
    write_jsonl(
        tmp_path / "results/_ci_smoke/raw/run1/results.jsonl",
        [
            result(label="A", score=1.0).model_copy(update={"study": "_ci_smoke"}),
            result(label="B", score=0.5).model_copy(update={"study": "_ci_smoke"}),
        ],
    )
    assert client.get("/api/analysis/_ci_smoke", params={"run_id": "run1"}).status_code == 200
    ok = client.post("/api/reports/_ci_smoke", json={"run_id": "run1"})
    assert ok.status_code == 200, ok.text
    path = tmp_path / "results/_ci_smoke/analysis/summary.json"
    summary = json.loads(path.read_text(encoding="utf-8"))
    summary[field] = value
    path.write_text(json.dumps(summary), encoding="utf-8")
    before = {p: p.read_bytes() for p in (tmp_path / "report").rglob("*") if p.is_file()}
    for template in ("summary", "leaderboard", "hypotheses", "limitations", "blog"):
        response = client.post(
            "/api/reports/_ci_smoke", json={"run_id": "run1", "template": template}
        )
        assert response.status_code == 409, (template, response.text)
        assert "crucible analyze --study _ci_smoke --run-id run1 --force" in response.text
    after = {p: p.read_bytes() for p in (tmp_path / "report").rglob("*") if p.is_file()}
    assert after == before
