"""End-to-end `_ci_smoke` test and add-model-without-code-changes test (AC1, AC2)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml
from crucible.cli import app
from crucible.mock_backend import MockBackendConfig, MockServerThread
from crucible.schema import Result
from typer.testing import CliRunner

REPO_ROOT = Path(__file__).resolve().parent.parent
cli_runner = CliRunner()


def test_ci_smoke_e2e_run_validate_analyze_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree(REPO_ROOT / "models", tmp_path / "models")
    shutil.copytree(REPO_ROOT / "studies", tmp_path / "studies")
    monkeypatch.chdir(tmp_path)

    with MockServerThread(MockBackendConfig(model_id="mock-model-a")) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)

        res_run = cli_runner.invoke(
            app,
            ["run", "--study", "studies/_ci_smoke", "--run-id", "ci_e2e_1"],
        )
        assert res_run.exit_code == 0, res_run.stdout

        jsonl_path = tmp_path / "results" / "_ci_smoke" / "raw" / "ci_e2e_1" / "results.jsonl"
        assert jsonl_path.exists()
        lines = [ln for ln in jsonl_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert len(lines) == 12
        for ln in lines:
            rec = Result.model_validate_json(ln)
            assert rec.score == 1.0
            assert rec.passed is True

        res_val = cli_runner.invoke(app, ["validate", "results/_ci_smoke/raw/ci_e2e_1"])
        assert res_val.exit_code == 0, res_val.stdout

        res_ana = cli_runner.invoke(
            app, ["analyze", "--study", "studies/_ci_smoke", "--run-id", "ci_e2e_1"]
        )
        assert res_ana.exit_code == 0, res_ana.stdout

        res_rep = cli_runner.invoke(
            app, ["report", "--study", "studies/_ci_smoke", "--run-id", "ci_e2e_1"]
        )
        assert res_rep.exit_code == 0, res_rep.stdout
        report_file = tmp_path / "report" / "_ci_smoke" / "ci_e2e_1" / "summary.md"
        assert report_file.exists()
        assert "Crucible Report: _ci_smoke" in report_file.read_text(encoding="utf-8")


def test_add_model_without_code_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shutil.copytree(REPO_ROOT / "models", tmp_path / "models")
    shutil.copytree(REPO_ROOT / "studies", tmp_path / "studies")
    monkeypatch.chdir(tmp_path)

    # Add models/_mock-c.yaml + one-line study change
    raw_c = yaml.safe_load((tmp_path / "models" / "_mock-a.yaml").read_text())
    raw_c["id"] = "_mock-c"
    raw_c["display_name"] = "Mock Model C"
    (tmp_path / "models" / "_mock-c.yaml").write_text(yaml.safe_dump(raw_c, sort_keys=False))

    study_yaml = tmp_path / "studies" / "_ci_smoke" / "study.yaml"
    study_data = yaml.safe_load(study_yaml.read_text())
    study_data["models"]["C"] = "_mock-c"
    study_yaml.write_text(yaml.safe_dump(study_data, sort_keys=False))

    with MockServerThread(MockBackendConfig(model_id="mock-model-a")) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        res = cli_runner.invoke(
            app,
            ["run", "--study", "studies/_ci_smoke", "--models", "C", "--run-id", "add_model_run"],
        )
        assert res.exit_code == 0, res.stdout
        jsonl_path = tmp_path / "results" / "_ci_smoke" / "raw" / "add_model_run" / "results.jsonl"
        lines = [ln for ln in jsonl_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert len(lines) == 8  # _mock-c (on+off) * 2 seeds * 2 tasks
        assert all(Result.model_validate_json(ln).model_id == "_mock-c" for ln in lines)
