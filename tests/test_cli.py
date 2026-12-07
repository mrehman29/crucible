"""Tests for Typer CLI commands in crucible/cli.py."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from crucible.cli import app
from crucible.mock_backend import MockBackendConfig, MockServerThread
from typer.testing import CliRunner

REPO_ROOT = Path(__file__).resolve().parent.parent
runner = CliRunner()


def test_cli_models_and_study_commands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shutil.copytree(REPO_ROOT / "models", tmp_path / "models")
    shutil.copytree(REPO_ROOT / "studies", tmp_path / "studies")
    monkeypatch.chdir(tmp_path)

    res_list = runner.invoke(app, ["models", "list"])
    assert res_list.exit_code == 0
    assert "_mock-a" in res_list.stdout

    res_show = runner.invoke(app, ["models", "show", "_mock-a"])
    assert res_show.exit_code == 0
    assert "Mock Model A" in res_show.stdout

    res_val = runner.invoke(app, ["study", "validate", "studies/_ci_smoke"])
    assert res_val.exit_code == 0

    res_new = runner.invoke(app, ["study", "new", "cli-study"])
    assert res_new.exit_code == 0
    assert (tmp_path / "studies" / "cli-study" / "study.yaml").exists()


def test_models_check_mock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shutil.copytree(REPO_ROOT / "models", tmp_path / "models")
    shutil.copytree(REPO_ROOT / "studies", tmp_path / "studies")
    monkeypatch.chdir(tmp_path)

    with MockServerThread(MockBackendConfig(model_id="mock-model-a")) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        res = runner.invoke(app, ["models", "check", "_mock-a"])
        assert res.exit_code == 0
        assert "endpoint_reachable" in res.stdout
        assert "thinking_toggle" in res.stdout
