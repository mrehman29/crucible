"""S3 real context_overflow test through frozen runner and OpenAIClient (R-2)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

_SUITES_DIR = str(Path(__file__).resolve().parent.parent.parent)
if _SUITES_DIR not in sys.path:
    sys.path.insert(0, _SUITES_DIR)

from crucible.backends.base import LoadedInfo  # noqa: E402
from crucible.mock_backend import MockBackendConfig, MockServerThread  # noqa: E402
from crucible.registry import load_plugins  # noqa: E402
from crucible.runner import RunConfig, execute_run  # noqa: E402
from crucible.schema import Result  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent


class _FakeBackend:
    def __init__(self, loaded_ctx: int) -> None:
        self._loaded_ctx = loaded_ctx

    def managed(self, model: Any) -> bool:
        return True

    def prepare(self, model: Any) -> None:
        return None

    def verify(self, model: Any) -> LoadedInfo:
        return LoadedInfo(
            model_key=model.serving.server_model_key,
            loaded_ctx=self._loaded_ctx,
        )

    def env_info(self) -> dict[str, Any]:
        return {"backend": "fake", "engine": "fake"}

    def teardown(self, model: Any) -> None:
        return None


def _write_overflow_study(study_dir: Path) -> None:
    study_dir.mkdir(parents=True, exist_ok=True)
    (study_dir / "study.yaml").write_text(
        """
name: s3_overflow_study
title: S3 overflow test
models:
  A: _mock-a
  B: _mock-b
thinking_modes: [off]
suites: [s3_longctx]
suite_options:
  s3_longctx:
    lengths: [4096, 16384]
    depths: [50]
    types: [multi_hop]
    per_cell: 1
    allow_overflow: true
seeds:
  public: [1]
""",
        encoding="utf-8",
    )


def test_s3_real_context_overflow_server_400_and_loaded_ctx(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-2: 16k bucket triggers real context_overflow via MockServerThread and loaded_ctx."""
    load_plugins(REPO_ROOT)

    # Case 1: MockServerThread(ctx_len=8192) returns HTTP 400 context_length_exceeded for 16k
    cfg1 = MockBackendConfig(model_id="mock-model-a", ctx_len=8192)
    with MockServerThread(cfg1) as srv1:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv1.base_url)
        study1 = tmp_path / "studies1" / "s3_overflow_study"
        _write_overflow_study(study1)
        res1 = tmp_path / "results1"
        summary1 = execute_run(
            RunConfig(
                study_dir=study1,
                models_dir=REPO_ROOT / "models",
                results_dir=res1,
                run_id="ovf1",
                model_labels=["A"],
            ),
            backend_factory=lambda m: _FakeBackend(loaded_ctx=8192),
        )
        assert summary1.status == "done"
        assert summary1.errors_by_type["context_overflow"] == 1
        rows1 = [
            Result.model_validate_json(ln)
            for ln in (res1 / "s3_overflow_study" / "raw" / "ovf1" / "results.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        by_len1 = {int(r.meta["bucket"]): r for r in rows1}
        assert by_len1[4096].error is None
        assert by_len1[16384].error == "context_overflow"
        assert by_len1[16384].score == 0.0

    # Case 2: Server has large ctx_len (32768), but runner LoadedInfo.loaded_ctx=8192 -> prompt_tokens > loaded_ctx
    cfg2 = MockBackendConfig(model_id="mock-model-a", ctx_len=32768)
    with MockServerThread(cfg2) as srv2:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv2.base_url)
        study2 = tmp_path / "studies2" / "s3_overflow_study"
        _write_overflow_study(study2)
        res2 = tmp_path / "results2"
        summary2 = execute_run(
            RunConfig(
                study_dir=study2,
                models_dir=REPO_ROOT / "models",
                results_dir=res2,
                run_id="ovf2",
                model_labels=["A"],
            ),
            backend_factory=lambda m: _FakeBackend(loaded_ctx=8192),
        )
        assert summary2.status == "done"
        assert summary2.errors_by_type["context_overflow"] == 1
        rows2 = [
            Result.model_validate_json(ln)
            for ln in (res2 / "s3_overflow_study" / "raw" / "ovf2" / "results.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        by_len2 = {int(r.meta["bucket"]): r for r in rows2}
        assert by_len2[4096].error is None
        assert by_len2[16384].error == "context_overflow"
        assert by_len2[16384].score == 0.0
