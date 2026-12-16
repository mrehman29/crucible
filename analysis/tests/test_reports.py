"""WP4 report templates, fact checks, CLI gates, and atomic retry coverage."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
from crucible.cli import app
from crucible.service import ServiceContext, ServiceError, reports
from crucible.service.analysis import get_analysis
from typer.testing import CliRunner

import analysis
from analysis import _io
from analysis.load import Dataset

from .conftest import result, write_jsonl

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNNER = CliRunner()


def _fixture_root(tmp_path: Path) -> None:
    shutil.copytree(REPO_ROOT / "models", tmp_path / "models")
    shutil.copytree(REPO_ROOT / "studies", tmp_path / "studies")
    records = [
        result(label="A", score=1.0).model_copy(update={"study": "_ci_smoke"}),
        result(label="B", score=0.5).model_copy(update={"study": "_ci_smoke"}),
    ]
    write_jsonl(tmp_path / "results/_ci_smoke/raw/run1/results.jsonl", records)


def test_all_templates_and_fact_check_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    ids = {item["id"] for item in reports.list_templates()}
    assert ids == {"summary", "leaderboard", "hypotheses", "limitations", "blog"}
    for template in sorted(ids):
        output = reports.generate_report(ctx, "_ci_smoke", template=template, run_id="run1")
        assert Path(output["path"]).is_file()
        assert all(row["status"] == "match" for row in output["fact_check"])
    assert (tmp_path / "report/_ci_smoke/run1/fact_check.md").exists()


def test_blog_renders_real_analyzed_summary_with_fact_checked_sections(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    records = [
        result(
            label=label,
            score=1.0 if seed == 1 else 0.5,
            suite="_smoke_math",
            thinking=thinking,
            seed=seed,
            error="parse_error" if label == "B" and seed == 2 else None,
        ).model_copy(update={"study": "_ci_smoke"})
        for label in ("A", "B")
        for thinking in (True, False)
        for seed in (1, 2)
    ]
    write_jsonl(tmp_path / "results/_ci_smoke/raw/run1/results.jsonl", records)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)

    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    assert summary["charts"]
    assert summary["comparisons"]
    assert summary["hypotheses"]
    assert summary["errors"]
    assert summary["surprises"]

    output = reports.generate_report(ctx, "_ci_smoke", template="blog", run_id="run1")
    assert Path(output["path"]).is_file()
    assert all(row["status"] == "match" for row in output["fact_check"])


def test_all_templates_accept_quantduel_study_prose(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree(REPO_ROOT / "models", tmp_path / "models")
    (tmp_path / "studies").mkdir()
    shutil.copytree(REPO_ROOT / "studies/quantduel", tmp_path / "studies/quantduel")
    records = [
        result(label=label, score=0.5, suite="s1_coding", seed=1).model_copy(
            update={"study": "quantduel", "model_id": f"model_{label.lower()}"}
        )
        for label in ("M1", "M2", "M3")
    ]
    write_jsonl(tmp_path / "results/quantduel/raw/run1/results.jsonl", records)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "quantduel", run_id="run1")
    for template in (item["id"] for item in reports.list_templates()):
        output = reports.generate_report(
            ctx, "quantduel", template=template, run_id="run1", ack_wording=True
        )
        assert all(row["status"] != "mismatch" for row in output["fact_check"])


def test_summary_accepts_digit_model_labels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    study_yaml = tmp_path / "studies/_ci_smoke/study.yaml"
    text = study_yaml.read_text(encoding="utf-8")
    text = text.replace("A:", "m-27b:").replace("B:", "m-35b:")
    text = text.replace("a: A", "a: m-27b").replace("b: B", "b: m-35b")
    text = text.replace("[A, B]", "[m-27b, m-35b]")
    study_yaml.write_text(text, encoding="utf-8")
    raw = tmp_path / "results/_ci_smoke/raw/run1/results.jsonl"
    records = [
        result(label="m-27b", score=1.0).model_copy(
            update={"study": "_ci_smoke", "model_id": "model_a"}
        ),
        result(label="m-35b", score=0.5).model_copy(
            update={"study": "_ci_smoke", "model_id": "model_b"}
        ),
    ]
    write_jsonl(raw, records)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    output = reports.generate_report(ctx, "_ci_smoke", run_id="run1")
    assert all(row["status"] == "match" for row in output["fact_check"])
    for template in (item["id"] for item in reports.list_templates()):
        output = reports.generate_report(ctx, "_ci_smoke", template=template, run_id="run1")
        assert all(row["status"] == "match" for row in output["fact_check"])


def test_analysis_cache_recomputes_for_study_changes_and_missing_charts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    first = analysis.analyze_study(
        study="_ci_smoke",
        run_id="run1",
        results_dir=tmp_path / "results",
        studies_dir=tmp_path / "studies",
        models_dir=tmp_path / "models",
    )
    study_yaml = tmp_path / "studies/_ci_smoke/study.yaml"
    study_yaml.write_text(
        study_yaml.read_text(encoding="utf-8").replace("id: C1", "id: C9"), encoding="utf-8"
    )
    changed = analysis.analyze_study(
        study="_ci_smoke",
        run_id="run1",
        results_dir=tmp_path / "results",
        studies_dir=tmp_path / "studies",
        models_dir=tmp_path / "models",
    )
    assert changed["inputs_fingerprint"] != first["inputs_fingerprint"]
    assert {item["id"] for item in changed["comparisons"]} == {"C9"}
    shutil.rmtree(tmp_path / "results/_ci_smoke/analysis/charts")
    recomputed = analysis.analyze_study(
        study="_ci_smoke",
        run_id="run1",
        results_dir=tmp_path / "results",
        studies_dir=tmp_path / "studies",
        models_dir=tmp_path / "models",
    )
    assert (tmp_path / "results/_ci_smoke/analysis/charts/manifest.json").is_file()
    assert recomputed["inputs_fingerprint"] == changed["inputs_fingerprint"]


def test_analysis_cache_reuses_unchanged_summary_and_force_recomputes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)

    def run_analysis(*, force: bool = False) -> dict[str, Any]:
        return analysis.analyze_study(
            study="_ci_smoke",
            run_id="run1",
            results_dir=tmp_path / "results",
            studies_dir=tmp_path / "studies",
            models_dir=tmp_path / "models",
            force=force,
        )

    run_analysis()
    original = analysis.analyze_dataset
    calls = 0

    def counted(dataset: Dataset, **options: Any) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return original(dataset, **options)

    monkeypatch.setattr(analysis, "analyze_dataset", counted)
    run_analysis()
    assert calls == 0
    run_analysis(force=True)
    assert calls == 1


def test_analysis_cache_invalidates_when_analysis_version_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)

    def run_analysis() -> dict[str, Any]:
        return analysis.analyze_study(
            study="_ci_smoke",
            run_id="run1",
            results_dir=tmp_path / "results",
            studies_dir=tmp_path / "studies",
            models_dir=tmp_path / "models",
        )

    first = run_analysis()
    original = analysis.analyze_dataset
    calls = 0

    def counted(dataset: Dataset, **options: Any) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return original(dataset, **options)

    monkeypatch.setattr(analysis, "analyze_dataset", counted)
    monkeypatch.setattr(analysis, "ANALYSIS_VERSION", "test-version-bump")
    refreshed = run_analysis()
    assert calls == 1
    assert refreshed["inputs_fingerprint"] != first["inputs_fingerprint"]


def test_fact_check_replaces_template_section(tmp_path: Path) -> None:
    _fixture_root(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    fact_check = (tmp_path / "report/_ci_smoke/run1/fact_check.md").read_text(encoding="utf-8")
    assert fact_check.count("## summary") == 1


def test_cli_missing_raw_data_and_ack_wording_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import re

    shutil.copytree(REPO_ROOT / "models", tmp_path / "models")
    shutil.copytree(REPO_ROOT / "studies", tmp_path / "studies")
    monkeypatch.chdir(tmp_path)
    cli_env = {"NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "200"}
    missing = RUNNER.invoke(app, ["analyze", "--study", "studies/_ci_smoke"], env=cli_env)
    assert missing.exit_code != 0
    missing_text = " ".join(re.sub(r"\x1b\[[0-9;]*m", "", missing.output).split())
    assert "raw JSONL" in missing_text
    help_res = RUNNER.invoke(app, ["report", "--help"], env=cli_env)
    help_text = " ".join(re.sub(r"\x1b\[[0-9;]*m", "", help_res.output).split())
    assert "--ack-wording" in help_text


def test_fact_check_mismatch_and_atomic_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    reports.generate_report(ctx, "_ci_smoke", run_id="run1")
    original = (tmp_path / "report/_ci_smoke/run1/summary.md").read_text(encoding="utf-8")
    monkeypatch.setattr(
        _io,
        "atomic_write_text",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("interrupt")),
    )
    with pytest.raises(OSError):
        reports.generate_report(ctx, "_ci_smoke", run_id="run1")
    assert (tmp_path / "report/_ci_smoke/run1/summary.md").read_text(encoding="utf-8") == original


def test_report_requires_persisted_analysis(tmp_path: Path) -> None:
    _fixture_root(tmp_path)
    with pytest.raises(ServiceError) as exc:
        reports.generate_report(ServiceContext(root_dir=tmp_path), "_ci_smoke", run_id="run1")
    assert exc.value.status_code == 409


def test_report_invalid_name_does_not_create_analysis_lock(tmp_path: Path) -> None:
    _fixture_root(tmp_path)
    with pytest.raises(ServiceError) as exc:
        reports.generate_report(ServiceContext(root_dir=tmp_path), "Bad_Name")
    assert exc.value.status_code == 422
    assert not (tmp_path / "results/Bad_Name/analysis/.lock").exists()


def test_report_rejects_run_id_mismatch(tmp_path: Path) -> None:
    _fixture_root(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    with pytest.raises(ServiceError, match="run_id") as exc:
        reports.generate_report(ctx, "_ci_smoke", run_id="run2")
    assert exc.value.status_code == 409


def test_comparative_wording_requires_acknowledgement(tmp_path: Path) -> None:
    _fixture_root(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    study_yaml = tmp_path / "studies/_ci_smoke/study.yaml"
    study_yaml.write_text(
        study_yaml.read_text(encoding="utf-8").replace("CI Smoke Study", "A is better"),
        encoding="utf-8",
    )
    with pytest.raises(ServiceError, match="wording") as exc:
        reports.generate_report(ctx, "_ci_smoke", run_id="run1")
    assert exc.value.status_code == 409
    output = reports.generate_report(ctx, "_ci_smoke", run_id="run1", ack_wording=True)
    assert any(row["status"] == "wording" for row in output["fact_check"])


@pytest.mark.parametrize("status", ["mismatch", "wording"])
def test_fact_check_gates_and_wording_ack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    _fixture_root(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    monkeypatch.setattr(
        reports,
        "_fact_rows",
        lambda *_args: [{"claim": "claim", "source": "/x", "value": 1, "status": status}],
    )
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    with pytest.raises(ServiceError) as exc:
        reports.generate_report(ctx, "_ci_smoke", run_id="run1")
    assert exc.value.status_code == 409
    if status == "wording":
        output = reports.generate_report(ctx, "_ci_smoke", run_id="run1", ack_wording=True)
        assert output["fact_check"][0]["status"] == "wording"


def test_multi_run_report_uses_inputs_fingerprint_instead_of_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree(REPO_ROOT / "models", tmp_path / "models")
    shutil.copytree(REPO_ROOT / "studies", tmp_path / "studies")
    write_jsonl(
        tmp_path / "results/_ci_smoke/raw/run_a/results.jsonl",
        [result(label="A", score=1.0).model_copy(update={"study": "_ci_smoke", "run_id": "run_a"})],
    )
    write_jsonl(
        tmp_path / "results/_ci_smoke/raw/run_b/results.jsonl",
        [result(label="B", score=0.5).model_copy(update={"study": "_ci_smoke", "run_id": "run_b"})],
    )
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke")
    assert summary["run_id"] is None
    for tmpl in ("summary", "blog"):
        out = reports.generate_report(ctx, "_ci_smoke", template=tmpl)
        rendered = Path(out["path"]).read_text(encoding="utf-8")
        assert "`None`" not in rendered
        assert summary["inputs_fingerprint"] in rendered
        assert all(row["status"] == "match" for row in out["fact_check"])


def test_summary_renders_legacy_pooled_comparisons_without_mode_summaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    summary_path = tmp_path / "results/_ci_smoke/analysis/summary.json"
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
    assert payload["comparisons"], "fixture must produce pooled comparisons"
    payload.pop("comparison_summaries")
    summary_path.write_text(json.dumps(payload), encoding="utf-8")
    output = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    content = Path(output["path"]).read_text(encoding="utf-8")
    assert "Pooled modes (legacy analysis payload)" in content
    sources = {row["source"] for row in output["fact_check"]}
    assert "/comparisons/0/diff" in sources
    assert all(row["status"] == "match" for row in output["fact_check"])


def test_summary_inlines_limitations_without_dangling_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    output = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    content = Path(output["path"]).read_text(encoding="utf-8")
    assert "## Limitations" in content
    assert "(limitations.md)" not in content
    assert "exact McNemar" in content
