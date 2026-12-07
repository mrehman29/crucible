"""WP1 boundary verification tests (B1-B7) and E2E runner integration (C11)."""

from __future__ import annotations

import json
import re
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
from crucible.config import load_model_spec  # noqa: E402
from crucible.mock_backend import MockBackendConfig, MockServerThread  # noqa: E402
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
            model_key=model.serving.server_model_key,
            loaded_ctx=model.serving.ctx_len,
        )

    def env_info(self) -> dict[str, Any]:
        return {"backend": "fake", "engine": "fake"}

    def teardown(self, model: Any) -> None:
        return None


def _sse_ok(text: str = "ANSWER: 42", prompt_tokens: int = 20) -> bytes:
    chunk1 = {
        "id": "chatcmpl-1",
        "object": "chat.completion.chunk",
        "choices": [
            {"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": None}
        ],
    }
    chunk2 = {
        "id": "chatcmpl-1",
        "object": "chat.completion.chunk",
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": 4,
            "total_tokens": prompt_tokens + 4,
        },
    }
    lines = [
        f"data: {json.dumps(chunk1)}\n\n",
        f"data: {json.dumps(chunk2)}\n\n",
        "data: [DONE]\n\n",
    ]
    return "".join(lines).encode("utf-8")


def _write_study(
    study_dir: Path,
    suite_name: str,
    *,
    n_tasks: int = 4,
    public_seeds: list[int] | None = None,
    private_env: str | None = None,
    thinking_modes: list[str] | None = None,
) -> None:
    study_dir.mkdir(parents=True, exist_ok=True)
    pub = public_seeds if public_seeds is not None else [1]
    modes = thinking_modes if thinking_modes is not None else ["off"]
    priv_line = f"\n  private_env: {private_env}" if private_env else ""
    (study_dir / "study.yaml").write_text(
        f"""
name: {study_dir.name}
title: Test study
models:
  A: _mock-a
  B: _mock-b
thinking_modes: {json.dumps(modes)}
suites: [{suite_name}]
suite_options:
  {suite_name}:
    n_tasks: {n_tasks}
seeds:
  public: {json.dumps(pub)}{priv_line}
""",
        encoding="utf-8",
    )


def test_b1_retry_429_then_200_and_503_through_runner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B1: 429 then 200 (MockTransport) and 503 then 200 through execute_run."""
    load_plugins(REPO_ROOT)
    model = load_model_spec(REPO_ROOT / "models" / "_mock-a.yaml")
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, text="rate limited")
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse_ok("ANSWER: 42"),
        )

    client = OpenAIClient(retry_delays=(0.0, 0.0, 0.0), transport=httpx.MockTransport(handler))
    comp = client.complete(model, [{"role": "user", "content": "hi"}], thinking=False)
    assert attempts == 2
    assert comp.error is None
    assert comp.text == "ANSWER: 42"

    cfg = MockBackendConfig(model_id="mock-model-a", fail_first_n=1, fail_status=503)
    with MockServerThread(cfg) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        study_dir = tmp_path / "studies" / "b1_study"
        _write_study(study_dir, "s4_reasoning", n_tasks=1)
        summary = execute_run(
            RunConfig(
                study_dir=study_dir,
                models_dir=REPO_ROOT / "models",
                results_dir=tmp_path / "results",
                run_id="b1_run",
                model_labels=["A"],
                client_retry_delays=(0.0, 0.0, 0.0),
            ),
            backend_factory=lambda m: _FakeBackend(),
        )
        assert summary.status == "done"
        assert summary.errors_by_type.get("api_error", 0) == 0
        lines = (
            (tmp_path / "results" / "b1_study" / "raw" / "b1_run" / "results.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        assert len(lines) == 1
        assert Result.model_validate_json(lines[0]).error is None


def test_b2_500_exhausts_retries_records_one_api_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B2: 500 on every attempt exhausts retries (4 requests), scores 0, 1 row."""
    load_plugins(REPO_ROOT)
    model = load_model_spec(REPO_ROOT / "models" / "_mock-a.yaml")
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(500, text="server error")

    client = OpenAIClient(retry_delays=(0.0, 0.0, 0.0), transport=httpx.MockTransport(handler))
    comp = client.complete(model, [{"role": "user", "content": "hi"}], thinking=False)
    assert attempts == 4
    assert comp.error == "api_error"

    cfg = MockBackendConfig(model_id="mock-model-a", fail_first_n=10, fail_status=500)
    with MockServerThread(cfg) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        study_dir = tmp_path / "studies" / "b2_study"
        _write_study(study_dir, "s4_reasoning", n_tasks=1)
        summary = execute_run(
            RunConfig(
                study_dir=study_dir,
                models_dir=REPO_ROOT / "models",
                results_dir=tmp_path / "results",
                run_id="b2_run",
                model_labels=["A"],
                client_retry_delays=(0.0, 0.0, 0.0),
            ),
            backend_factory=lambda m: _FakeBackend(),
        )
        assert summary.errors_by_type["api_error"] == 1
        lines = (
            (tmp_path / "results" / "b2_study" / "raw" / "b2_run" / "results.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        assert len(lines) == 1
        res = Result.model_validate_json(lines[0])
        assert res.error == "api_error"
        assert res.score == 0.0


def test_b3_permanent_400_no_retry() -> None:
    """B3: permanent 400 (non-overflow) returns api_error with exactly 1 request."""
    model = load_model_spec(REPO_ROOT / "models" / "_mock-a.yaml")
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(400, text="bad request")

    client = OpenAIClient(retry_delays=(0.0, 0.0, 0.0), transport=httpx.MockTransport(handler))
    comp = client.complete(model, [{"role": "user", "content": "hi"}], thinking=False)
    assert attempts == 1
    assert comp.error == "api_error"


def test_b4_timeout_retries_and_records_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B4: ReadTimeout on every attempt -> error == 'timeout' after retries; one row."""
    load_plugins(REPO_ROOT)
    model = load_model_spec(REPO_ROOT / "models" / "_mock-a.yaml")
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("timed out")

    client = OpenAIClient(retry_delays=(0.0, 0.0, 0.0), transport=httpx.MockTransport(handler))
    comp = client.complete(model, [{"role": "user", "content": "hi"}], thinking=False)
    assert attempts == 1
    assert comp.error == "timeout"

    monkeypatch.setattr(
        "crucible.client.OpenAIClient.complete",
        lambda self, *args, **kwargs: comp,
    )
    study_dir = tmp_path / "studies" / "b4_study"
    _write_study(study_dir, "s4_reasoning", n_tasks=1)
    summary = execute_run(
        RunConfig(
            study_dir=study_dir,
            models_dir=REPO_ROOT / "models",
            results_dir=tmp_path / "results",
            run_id="b4_run",
            model_labels=["A"],
            client_retry_delays=(0.0, 0.0, 0.0),
        ),
        backend_factory=lambda m: _FakeBackend(),
    )
    assert summary.errors_by_type["timeout"] == 1
    lines = (
        (tmp_path / "results" / "b4_study" / "raw" / "b4_run" / "results.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assert len(lines) == 1
    assert Result.model_validate_json(lines[0]).error == "timeout"


def test_b5_b6_interrupt_crash_torn_write_and_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B5 + B6: pause/resume, mid-run crash/resume, and torn JSONL line recovery."""
    load_plugins(REPO_ROOT)
    cfg = MockBackendConfig(model_id="mock-model-a")
    with MockServerThread(cfg) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        study_dir = tmp_path / "studies" / "b5_study"
        _write_study(study_dir, "s4_reasoning", n_tasks=6)
        results_dir = tmp_path / "results"

        # (i) Pause after 2 task_result events, then resume
        seen_results = 0

        def should_pause() -> bool:
            return seen_results >= 2

        def on_event(ev_type: str, payload: dict[str, Any]) -> None:
            nonlocal seen_results
            if ev_type == "task_result":
                seen_results += 1

        paused_summary = execute_run(
            RunConfig(
                study_dir=study_dir,
                models_dir=REPO_ROOT / "models",
                results_dir=results_dir,
                run_id="b5_pause",
                model_labels=["A"],
            ),
            should_pause=should_pause,
            on_event=on_event,
            backend_factory=lambda m: _FakeBackend(),
        )
        assert paused_summary.status == "paused"
        assert paused_summary.tasks_done == 2

        # B6: append a torn half-line to results.jsonl before resuming
        jsonl_path = results_dir / "b5_study" / "raw" / "b5_pause" / "results.jsonl"
        with jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write('{"study": "b5_study", "run_id": "b5_pause", "trun')

        resumed = execute_run(
            RunConfig(
                study_dir=study_dir,
                models_dir=REPO_ROOT / "models",
                results_dir=results_dir,
                run_id="b5_pause",
                model_labels=["A"],
            ),
            backend_factory=lambda m: _FakeBackend(),
        )
        assert resumed.status == "done"
        assert resumed.tasks_done == resumed.tasks_total == 6
        rows = [
            Result.model_validate_json(line)
            for line in jsonl_path.read_text(encoding="utf-8").splitlines()
        ]
        keys = [
            (r.study, r.suite, r.task_id, r.seed_set, r.seed, r.model_id, r.thinking) for r in rows
        ]
        assert len(keys) == len(set(keys)) == 6

        # (ii) Backend raises mid-run after 2 tasks, then resume with healthy backend
        study_dir_2 = tmp_path / "studies" / "b5_crash_study"
        _write_study(study_dir_2, "s4_reasoning", n_tasks=5)
        call_count = 0

        def flaky_complete(self: Any, *args: Any, **kwargs: Any) -> Any:
            nonlocal call_count
            call_count += 1
            if call_count > 2:
                raise RuntimeError("simulated mid-run crash")
            return orig_complete(self, *args, **kwargs)

        orig_complete = OpenAIClient.complete
        monkeypatch.setattr("crucible.client.OpenAIClient.complete", flaky_complete)
        with pytest.raises(RuntimeError, match="simulated mid-run crash"):
            execute_run(
                RunConfig(
                    study_dir=study_dir_2,
                    models_dir=REPO_ROOT / "models",
                    results_dir=results_dir,
                    run_id="b5_crash",
                    model_labels=["A"],
                ),
                backend_factory=lambda m: _FakeBackend(),
            )
        monkeypatch.setattr("crucible.client.OpenAIClient.complete", orig_complete)
        recovered = execute_run(
            RunConfig(
                study_dir=study_dir_2,
                models_dir=REPO_ROOT / "models",
                results_dir=results_dir,
                run_id="b5_crash",
                model_labels=["A"],
            ),
            backend_factory=lambda m: _FakeBackend(),
        )
        assert recovered.status == "done"
        assert recovered.tasks_done == recovered.tasks_total == 5
        rows2 = [
            Result.model_validate_json(line)
            for line in (results_dir / "b5_crash_study" / "raw" / "b5_crash" / "results.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        keys2 = [
            (r.study, r.suite, r.task_id, r.seed_set, r.seed, r.model_id, r.thinking) for r in rows2
        ]
        assert len(keys2) == len(set(keys2)) == 5


@pytest.mark.parametrize("suite_name", ["s3_longctx", "s4_reasoning", "s5_ifeval", "s7_honesty"])
def test_b7_public_and_private_seed_persistence_and_non_leakage(
    suite_name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B7: public vs private seed persistence, masking, and non-leakage per WP3 suite."""
    load_plugins(REPO_ROOT)
    raw_private_seed = "739182645"
    monkeypatch.setenv("CRUCIBLE_PRIVATE_SEEDS", raw_private_seed)
    monkeypatch.setenv("CRUCIBLE_SEED_HMAC_KEY", "test-hmac-key-for-wp3-b7")

    cfg = MockBackendConfig(model_id="mock-model-a")
    with MockServerThread(cfg) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)

        # (a) public run
        pub_study = tmp_path / "studies" / f"pub_{suite_name}"
        _write_study(pub_study, suite_name, n_tasks=4, public_seeds=[1])
        pub_res_dir = tmp_path / "results_pub"
        pub_summary = execute_run(
            RunConfig(
                study_dir=pub_study,
                models_dir=REPO_ROOT / "models",
                results_dir=pub_res_dir,
                run_id="pub_run",
                model_labels=["A"],
            ),
            backend_factory=lambda m: _FakeBackend(),
        )
        assert pub_summary.status == "done"
        pub_lines = (
            (pub_res_dir / f"pub_{suite_name}" / "raw" / "pub_run" / "results.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        assert len(pub_lines) == 4
        for line in pub_lines:
            r = Result.model_validate_json(line)
            assert r.seed == 1
            assert r.seed_set == "public"
            assert r.content_masked is False

        # (b) private run
        priv_study = tmp_path / "studies" / f"priv_{suite_name}"
        _write_study(
            priv_study,
            suite_name,
            n_tasks=4,
            public_seeds=[1],
            private_env="CRUCIBLE_PRIVATE_SEEDS",
        )
        priv_res_dir = tmp_path / "results_priv"
        events: list[tuple[str, dict[str, Any]]] = []
        priv_summary = execute_run(
            RunConfig(
                study_dir=priv_study,
                models_dir=REPO_ROOT / "models",
                results_dir=priv_res_dir,
                run_id="priv_run",
                model_labels=["A"],
                seed_set="private",
            ),
            on_event=lambda ev_type, payload: events.append((ev_type, payload)),
            backend_factory=lambda m: _FakeBackend(),
        )
        assert priv_summary.status == "done"
        study_out_dir = priv_res_dir / f"priv_{suite_name}"
        jsonl_text = (study_out_dir / "raw" / "priv_run" / "results.jsonl").read_text(
            encoding="utf-8"
        )
        for line in jsonl_text.splitlines():
            r = Result.model_validate_json(line)
            assert isinstance(r.seed, str)
            assert re.match(r"^#[0-9a-f]{4}…[0-9a-f]{2}$", r.seed)
            assert r.seed_set == "private"
            assert r.content_masked is True

        # Raw private seed must not appear in results.jsonl, state.json, config.json, SSE, outputs
        assert raw_private_seed not in jsonl_text
        for fname in ("state.json", "config.json"):
            fpath = study_out_dir / "runs" / "priv_run" / fname
            if fpath.exists():
                assert raw_private_seed not in fpath.read_text(encoding="utf-8")
        assert raw_private_seed not in json.dumps(events)
        for out_file in (study_out_dir / "outputs" / "priv_run").glob("*.json"):
            assert raw_private_seed not in out_file.read_text(encoding="utf-8")

        suite = get_suite(suite_name)
        priv_tasks = suite.generate(int(raw_private_seed), 4, {"n_tasks": 4})
        for t in priv_tasks:
            assert raw_private_seed not in t.task_id
            assert raw_private_seed not in (t.prompt or "")
            assert raw_private_seed not in json.dumps(suite.build_messages(t))
