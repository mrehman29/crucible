"""WP4 report templates, fact checks, CLI gates, and atomic retry coverage."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
from crucible.cli import app
from crucible.service import ServiceContext, ServiceError, reports
from crucible.service import report_evidence as evidence
from crucible.service.analysis import get_analysis
from typer.testing import CliRunner

import analysis
from analysis import _io
from analysis.load import Dataset

from .conftest import result, write_jsonl

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNNER = CliRunner()


def _chart_file(root: Path, summary: dict[str, Any], index: int = 0) -> str:
    """Content-addressed companion file name the summary report links for one chart."""
    from analysis.charts import render_chart

    chart = summary["charts"][index]
    data = render_chart(
        study=summary["study"],
        chart_id=chart,
        ext="png",
        results_dir=root / "results",
        summary=summary,
    )
    return f"{chart}-{hashlib.sha256(data).hexdigest()[:16]}.png"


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
    # The real QuantDuel caveats stay in place: they are bound to the published analysis
    # snapshot, so this partial one-suite run must omit them instead of failing on the
    # S1/S2/H2 pointers it cannot satisfy or repeating the published run's prose.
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
        if template in {"summary", "limitations", "blog"}:
            content = output["content"]
            assert "## Limitations" in content
            assert "study-specific caveats in `studies/quantduel/limitations.md` are omitted" in (
                content
            )
            for published_only in ("0.86", "15.47", "8 per model", "`s1_coding` has only"):
                assert published_only not in content
            rows = [r for r in output["fact_check"] if r["claim"] == "Study-specific caveats"]
            assert [r["status"] for r in rows] == ["omitted"]
            assert not any(
                str(r["claim"]).startswith("Study caveat /") for r in output["fact_check"]
            )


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
    real_fact_rows = reports._fact_rows
    # Keep the generator's own checked rows (its provenance rows among them); add one row
    # with the status under test.
    monkeypatch.setattr(
        reports,
        "_fact_rows",
        lambda *args: [
            *real_fact_rows(*args),
            {"claim": "claim", "source": "/x", "value": 1, "expected": 1, "status": status},
        ],
    )
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    with pytest.raises(ServiceError) as exc:
        reports.generate_report(ctx, "_ci_smoke", run_id="run1")
    assert exc.value.status_code == 409
    if status == "wording":
        output = reports.generate_report(ctx, "_ci_smoke", run_id="run1", ack_wording=True)
        assert next(r for r in output["fact_check"] if r["source"] == "/x")["status"] == "wording"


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


def _write_caveats(
    tmp_path: Path,
    body: str | bytes,
    *,
    fingerprint: str | None = None,
    study: str = "_ci_smoke",
) -> Path:
    path = tmp_path / "studies" / study / reports.STUDY_CAVEATS_FILENAME
    if isinstance(body, bytes):
        path.write_bytes(body)
    else:
        header = f"---\ninputs_fingerprint: {fingerprint}\n---\n" if fingerprint else ""
        path.write_text(header + body, encoding="utf-8")
    return path


def test_study_caveats_appear_in_summary_limitations_and_blog_with_checked_facts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    _write_caveats(
        tmp_path,
        "- **Post-hoc filter:** chosen after viewing results; unfiltered ratio about 0.86.\n"
        "- Covers {{fact:/total_results}} records; again {{fact:/total_results|.1f}} as a float.\n"
        "- Jinja is not evaluated here: {{ 7 * 7 }} stays literal.\n",
        fingerprint=summary["inputs_fingerprint"],
    )
    rendered: dict[str, str] = {}
    for template in ("summary", "limitations", "blog"):
        output = reports.generate_report(ctx, "_ci_smoke", template=template, run_id="run1")
        content = Path(output["path"]).read_text(encoding="utf-8")
        rendered[template] = content
        assert "## Study-specific caveats" in content
        assert "chosen after viewing results; unfiltered ratio about 0.86." in content
        assert f"Covers {summary['total_results']} records" in content
        assert f"again {summary['total_results']:.1f} as a float." in content
        assert "{{ 7 * 7 }} stays literal" in content
        rows = {row["source"]: row for row in output["fact_check"]}
        # Pointer facts are validated against the raw JSON value, not the rounded display.
        assert rows["/total_results"]["status"] == "match"
        formatted = [r for r in output["fact_check"] if r["source"] == "/total_results"]
        assert all(r["value"] == summary["total_results"] for r in formatted)
        assert all(r["status"] == "match" for r in formatted)
        caveat_rows = {
            r["status"]: r
            for r in output["fact_check"]
            if r["source"] == "studies/_ci_smoke/limitations.md"
        }
        assert caveat_rows["applied"]["value"].endswith(summary["inputs_fingerprint"])
        assert "0.86" in caveat_rows["authored"]["value"]
        assert "---" not in content.split("## Study-specific caveats", 1)[1]
    caveats = (
        reports.GENERATION_MARKER.sub("", rendered["limitations"])
        .split("## Study-specific caveats", 1)[1]
        .strip()
    )
    assert caveats in rendered["summary"]
    assert caveats in rendered["blog"]
    # The summary includes the hypotheses section too, but carries the caveats only once.
    assert rendered["summary"].count("## Study-specific caveats") == 1
    assert rendered["summary"].count("chosen after viewing results") == 1
    # The standalone hypotheses report qualifies its verdicts with the same caveats.
    hypotheses = reports.generate_report(ctx, "_ci_smoke", template="hypotheses", run_id="run1")
    standalone = Path(hypotheses["path"]).read_text(encoding="utf-8")
    assert standalone.count("## Study-specific caveats") == 1
    assert "gives the study-specific caveats bound to this analysis snapshot" in standalone
    assert "chosen after viewing results; unfiltered ratio about 0.86." in standalone
    assert standalone.index("## Study-specific caveats") < standalone.index("**Verdict:**")
    assert [
        r["status"] for r in hypotheses["fact_check"] if r["claim"] == "Study-specific caveats"
    ] == ["applied"]
    assert all(r["status"] != "mismatch" for r in hypotheses["fact_check"])
    # The leaderboard carries no caveat claims.
    output = reports.generate_report(ctx, "_ci_smoke", template="leaderboard", run_id="run1")
    assert "Study-specific caveats" not in output["content"]
    assert not any(
        str(row["claim"]).startswith("Study caveat") or row["status"] == "authored"
        for row in output["fact_check"]
    )


def test_study_without_caveats_file_renders_no_caveats_section(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    (tmp_path / "studies/_ci_smoke" / reports.STUDY_CAVEATS_FILENAME).unlink(missing_ok=True)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    output = reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    assert "Study-specific caveats" not in output["content"]
    assert all(row["status"] == "match" for row in output["fact_check"])


def test_study_caveat_pointer_mismatch_blocks_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    # Bound to this exact snapshot, an unresolvable pointer stays a hard error.
    _write_caveats(
        tmp_path,
        "- Missing value {{fact:/hypotheses/H404/observed|.2f}}.\n",
        fingerprint=summary["inputs_fingerprint"],
    )
    with pytest.raises(ServiceError) as excinfo:
        reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    assert excinfo.value.status_code == 409
    assert not (tmp_path / "report/_ci_smoke/run1/limitations.md").exists()


@pytest.mark.parametrize(
    ("body", "bind"),
    [
        ("- Bad spec {{fact:/total_results|.2e}}.\n", True),
        ("- Text spec on a string {{fact:/study|.2f}}.\n", True),
        (b"- not utf-8 \xff\xfe\n", False),
        ("- " + "x" * (64 * 1024) + "\n", False),
        ("---\ninputs_fingerprint: abc\n---\n- short digest\n", False),
        ("---\nrun_id: run1\n---\n- unknown key\n", False),
        ("---\ninputs_fingerprint: " + "a" * 64 + "\n- never closed\n", False),
    ],
    ids=[
        "unsupported-spec",
        "spec-on-text",
        "not-utf8",
        "too-large",
        "bad-fingerprint",
        "unknown-key",
        "unclosed-front-matter",
    ],
)
def test_study_caveats_reject_unsafe_or_malformed_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str | bytes, bind: bool
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    _write_caveats(tmp_path, body, fingerprint=summary["inputs_fingerprint"] if bind else None)
    with pytest.raises(ServiceError) as excinfo:
        reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    assert excinfo.value.status_code == 422
    assert not (tmp_path / "report/_ci_smoke/run1/limitations.md").exists()


@pytest.mark.parametrize("body", ["- Run {{fact:/run_id\n", "- Run {{ fact: /run_id }}.\n"])
def test_study_caveats_reject_tokens_that_start_like_a_fact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    _write_caveats(tmp_path, body, fingerprint=summary["inputs_fingerprint"])
    with pytest.raises(ServiceError, match="Malformed") as excinfo:
        reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    assert excinfo.value.status_code == 422


def test_study_caveats_allow_braces_and_fact_words_that_are_not_a_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    body = "- Prompts use `{{ name }}` placeholders. A known fact: run {{fact:/run_id}}.\n"
    _write_caveats(tmp_path, body, fingerprint=summary["inputs_fingerprint"])
    output = reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    assert "`{{ name }}` placeholders. A known fact: run run1." in output["content"]


def test_study_caveats_reject_symlinks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fixture_root(tmp_path)
    outside = tmp_path / "outside.md"
    outside.write_text("- secret\n", encoding="utf-8")
    (tmp_path / "studies/_ci_smoke" / reports.STUDY_CAVEATS_FILENAME).symlink_to(outside)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    with pytest.raises(ServiceError) as excinfo:
        reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    assert excinfo.value.status_code == 422


def test_quantduel_caveats_state_the_post_hoc_filter_and_known_gaps() -> None:
    """Regression for the published QuantDuel caveats (study-authored, outside the engine)."""
    bound, source = reports.split_caveats_binding(
        (REPO_ROOT / "studies/quantduel" / reports.STUDY_CAVEATS_FILENAME).read_text(
            encoding="utf-8"
        )
    )
    # Bound to the exact analysis snapshot of the tracked published report.
    published = (_published_quantduel() / "summary.md").read_text(encoding="utf-8")
    match = re.search(r"\*\*Inputs fingerprint:\*\* `([0-9a-f]{64})`", published)
    assert match is not None
    assert bound == match.group(1)
    s5_on = [
        {"metric": metric, "verdict": "no_significant_difference", "p_holm": 1.0}
        for metric in ("crucible_score", "s1", "s2", "s3", "s4")
    ]
    summary: dict[str, Any] = {
        "hypotheses": [{"id": "H2", "observed": 2.5352934494235946, "verdict": "supported"}],
        "comparison_summaries": {
            "on": [
                {
                    "rows": [
                        *s5_on,
                        {
                            "metric": "s5_ifeval",
                            "verdict": "no_significant_difference",
                            "p_holm": 0.17424093668787577,
                        },
                    ]
                },
                {
                    "rows": [
                        *s5_on,
                        {
                            "metric": "s5_ifeval",
                            "verdict": "a_higher",
                            "p_holm": 0.049005792685757665,
                        },
                    ]
                },
            ]
        },
        "modes_stats": {
            "all": {
                "M1": {
                    "suites": {
                        "s1_coding": {"tasks": 2, "n": 16},
                        "s2_tools": {"tasks": 2, "n": 16},
                    }
                }
            }
        },
    }
    claims: list[dict[str, Any]] = []

    def fact(claim: str, pointer: str, value: Any, display: str | None = None) -> str:
        claims.append({"claim": claim, "source": pointer, "value": value})
        return str(value if display is None else display)

    text, authored = reports._render_caveats(source, summary, fact, str, "\x1e")
    flat = " ".join(text.split())
    assert "was selected after viewing the results" in flat
    assert "not selected after" not in flat.lower()
    assert "about 0.86× and H2 was rejected" in flat
    assert (
        "pooled paired estimate (both thinking modes and both seed sets of this analysis "
        "snapshot) is 2.54× and H2 is supported"
    ) in flat
    # Two tasks give degenerate, not wide, M1-versus-M3 intervals; say so accurately.
    assert "intervals are degenerate (`[0.0, 0.0]`)" in flat
    assert "not certainty that the models are equal" in flat
    assert "wide intervals" not in flat
    assert "all thinking-off S6 speed rows (8 per model)" in flat
    assert "`s1_coding` has only 2 distinct tasks (16 graded results per model)" in flat
    assert "`s2_tools` only 2 (16 graded results per model)" in flat
    assert "VRAM" in flat and "licenses were not verified" in flat
    # The post-hoc v11 -> v12 significance-test change is disclosed with both changed
    # thinking-on s5 verdicts, their pointer-checked Holm p-values and the borderline flag.
    assert "Post-hoc significance-test change (analysis v11 to v12)" in flat
    assert "after the results were seen" in flat
    assert (
        "verdict went from `a_higher` (v11 Holm p 0.000917) to `no_significant_difference` "
        "(Holm p 0.174)"
    ) in flat
    assert (
        "verdict went from `no_significant_difference` (v11 Holm p 0.0736) to `a_higher` "
        "(Holm p 0.049, just below 0.05)"
    ) in flat
    assert "this verdict is borderline" in flat
    assert "exact task-cluster sign-flip test" in flat
    assert {"0.86", "50", "8", "65,536"} <= set(authored)
    assert "536" not in authored
    assert all(row["value"] is not None for row in claims), (
        "every caveat pointer must resolve in the full QuantDuel analysis"
    )
    assert reports._fact_rows(summary, claims) and all(
        row["status"] == "match" for row in reports._fact_rows(summary, claims)
    )
    assert not re.search(r"\b(better|wins|outperforms|faster)\b", flat, re.I)


def test_fact_check_table_keeps_multiline_values_in_one_row(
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
    assert "\n" in summary["surprises"]
    output = reports.generate_report(ctx, "_ci_smoke", template="blog", run_id="run1")
    surprises = next(row for row in output["fact_check"] if row["source"] == "/surprises")
    # Validation still compares the original multi-line JSON string.
    assert surprises["value"] == summary["surprises"]
    assert surprises["status"] == "match"
    table = (tmp_path / "report/_ci_smoke/run1/fact_check.md").read_text(encoding="utf-8")
    lines = [line for line in table.split("## blog", 1)[1].splitlines() if line.strip()]
    # The section opens with the report digest and the (empty) evidence inventory, then
    # only table rows.
    assert lines[0].startswith("Report file: `blog.md` sha256 `")
    assert lines[1] == evidence.PAYLOAD_LABEL
    assert lines[2] == evidence.PAYLOAD_FENCE
    # The payload keeps the exact multi-line value; only the table cell is display text.
    payload = evidence.parse_payload(lines[3].encode("ascii"))
    assert (
        next(r for r in payload["facts"] if r["source"] == "/surprises")["value"]
        == (summary["surprises"])
    )
    assert lines[4] == "```"
    assert lines[5] == "Evidence files: 0"
    lines = lines[6:]
    assert all(line.startswith("|") and line.endswith("|") for line in lines)
    row = next(line for line in lines if line.startswith("| Surprises |"))
    assert "<br>" in row
    assert row.count(" | ") == 3
    assert reports._table_cell("a|b\r\nc") == "a\\|b<br>c"


def test_leaderboard_counts_graded_results_and_summary_links_charts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    output = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    content = output["content"]
    assert "| Graded results |" in content
    assert "| Tasks |" not in content
    assert "not distinct tasks" in content
    assert summary["charts"]
    report_dir = Path(output["path"]).parent
    # Fresh tree: no tracked publication charts exist next to the report folder.
    assert not (tmp_path / "report/_ci_smoke/charts").exists()
    links = re.findall(r"^- \[([a-z0-9_]+)\]\(([^)]+)\)$", content, flags=re.M)
    assert [name for name, _ in links] == summary["charts"]
    for chart, target in links:
        match = re.fullmatch(rf"charts/{chart}-([0-9a-f]{{16}})\.png", target)
        assert match is not None, target
        resolved = (report_dir / target).resolve()
        assert resolved.is_relative_to(report_dir.resolve())
        data = resolved.read_bytes()
        assert data.startswith(b"\x89PNG\r\n\x1a\n")
        # Content-addressed and read-only.
        assert hashlib.sha256(data).hexdigest()[:16] == match.group(1)
        assert not resolved.stat().st_mode & 0o222
        assert f"`../charts/{chart}.png`" not in content


def test_blocked_report_writes_no_companion_charts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    _write_caveats(
        tmp_path,
        "- {{fact:/hypotheses/H404/observed}}\n",
        fingerprint=summary["inputs_fingerprint"],
    )
    with pytest.raises(ServiceError):
        reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert not (tmp_path / "report/_ci_smoke/run1/charts").exists()


def _caveat_status(output: dict[str, Any]) -> list[str]:
    return [r["status"] for r in output["fact_check"] if r["claim"] == "Study-specific caveats"]


def test_unbound_or_other_snapshot_caveats_are_omitted_but_report_exports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    body = "- Snapshot-only claim: ratio about 0.86 and {{fact:/hypotheses/H404/observed}}.\n"
    other = "0" * 64
    assert other != summary["inputs_fingerprint"]
    for fingerprint, expected in (
        (None, "do not name the analysis snapshot"),
        (other, f"describe the analysis snapshot with inputs fingerprint `{other}`"),
    ):
        _write_caveats(tmp_path, body, fingerprint=fingerprint)
        hyp = reports.generate_report(ctx, "_ci_smoke", template="hypotheses", run_id="run1")
        assert expected in hyp["content"]
        assert "generate the limitations template for the same analysis" in hyp["content"]
        # The neutral introduction never tells readers to apply omitted caveats.
        assert "qualify the verdicts" not in hyp["content"]
        assert "or states why they are omitted" in hyp["content"]
        assert "0.86" not in hyp["content"]
        assert _caveat_status(hyp) == ["omitted"]
        for template in ("limitations", "summary", "blog"):
            output = reports.generate_report(ctx, "_ci_smoke", template=template, run_id="run1")
            content = output["content"]
            assert Path(output["path"]).is_file()
            assert "## Limitations" in content
            assert "## Study-specific caveats" in content
            assert expected in content
            assert "generic limitations above still apply" in content
            # Neither the snapshot prose nor its (here unresolvable) pointers are used.
            assert "0.86" not in content
            assert not any(
                str(r["claim"]).startswith("Study caveat /") for r in output["fact_check"]
            )
            assert _caveat_status(output) == ["omitted"]
            assert all(r["status"] in {"match", "omitted"} for r in output["fact_check"]), output[
                "fact_check"
            ]
        if fingerprint is not None:
            assert summary["inputs_fingerprint"] in content


def test_caveats_bound_to_one_run_are_omitted_for_a_different_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    run1 = get_analysis(ctx, "_ci_smoke", run_id="run1")
    _write_caveats(
        tmp_path,
        "- Run-1 caveat over {{fact:/total_results}} records.\n",
        fingerprint=run1["inputs_fingerprint"],
    )
    applied = reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    assert _caveat_status(applied) == ["applied"]
    assert f"Run-1 caveat over {run1['total_results']} records." in applied["content"]
    # A second run makes the pooled scope a different snapshot.
    records = [
        result(label=label, score=0.5).model_copy(update={"study": "_ci_smoke", "run_id": "run2"})
        for label in ("A", "B")
    ]
    write_jsonl(tmp_path / "results/_ci_smoke/raw/run2/results.jsonl", records)
    pooled = get_analysis(ctx, "_ci_smoke")
    assert pooled["run_id"] is None
    assert pooled["inputs_fingerprint"] != run1["inputs_fingerprint"]
    output = reports.generate_report(ctx, "_ci_smoke", template="limitations")
    assert _caveat_status(output) == ["omitted"]
    assert "Run-1 caveat" not in output["content"]
    assert "(all runs pooled)" in output["content"]
    # The other single run is a different snapshot too.
    run2 = get_analysis(ctx, "_ci_smoke", run_id="run2")
    assert run2["inputs_fingerprint"] != run1["inputs_fingerprint"]
    output = reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run2")
    assert _caveat_status(output) == ["omitted"]
    assert "(run `run2`)" in output["content"]


@pytest.mark.parametrize("link", ["charts", "png"])
def test_companion_charts_refuse_symlinks_leading_outside_reports_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, link: str
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    outside = tmp_path / "outside"
    outside.mkdir()
    run_dir = tmp_path / "report/_ci_smoke/run1"
    run_dir.mkdir(parents=True)
    if link == "charts":
        (run_dir / "charts").symlink_to(outside, target_is_directory=True)
    else:
        (run_dir / "charts").mkdir()
        victim = outside / "victim.png"
        victim.write_bytes(b"keep")
        (run_dir / "charts" / _chart_file(tmp_path, summary)).symlink_to(victim)
    with pytest.raises(ServiceError) as excinfo:
        reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert excinfo.value.status_code == 403
    # Nothing was written: not outside, not the report, not the fact check.
    assert sorted(p.name for p in outside.iterdir()) == ([] if link == "charts" else ["victim.png"])
    if link == "png":
        assert (outside / "victim.png").read_bytes() == b"keep"
    assert not (run_dir / "summary.md").exists()
    assert not (run_dir / "fact_check.md").exists()


@pytest.mark.parametrize("link", ["charts-dir", "png-file"])
def test_companion_charts_refuse_symlinks_into_a_sibling_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, link: str
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    sibling = tmp_path / "report/_ci_smoke/other_run"
    (sibling / "charts").mkdir(parents=True)
    victim = sibling / "summary.md"
    victim.write_text("sibling report\n", encoding="utf-8")
    sibling_chart = sibling / "charts" / _chart_file(tmp_path, summary)
    sibling_chart.write_bytes(b"sibling chart")
    run_dir = tmp_path / "report/_ci_smoke/run1"
    run_dir.mkdir(parents=True)
    if link == "charts-dir":
        (run_dir / "charts").symlink_to(sibling / "charts", target_is_directory=True)
    else:
        (run_dir / "charts").mkdir()
        (run_dir / "charts" / _chart_file(tmp_path, summary)).symlink_to(victim)
    with pytest.raises(ServiceError) as excinfo:
        reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert excinfo.value.status_code == 403
    assert victim.read_text(encoding="utf-8") == "sibling report\n"
    assert sibling_chart.read_bytes() == b"sibling chart"
    assert sorted(p.name for p in (sibling / "charts").iterdir()) == [sibling_chart.name]
    assert not (run_dir / "summary.md").exists()
    assert not (run_dir / "fact_check.md").exists()


@pytest.mark.parametrize("link", ["charts-dir", "png-file"])
def test_companion_charts_refuse_symlinks_even_to_identical_files_inside_the_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, link: str
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    name = _chart_file(tmp_path, summary)
    run_dir = tmp_path / "report/_ci_smoke/run1"
    real = run_dir / "real-charts"
    real.mkdir(parents=True)
    from analysis.charts import render_chart

    data = render_chart(
        study="_ci_smoke",
        chart_id=summary["charts"][0],
        ext="png",
        results_dir=tmp_path / "results",
        summary=summary,
    )
    if link == "charts-dir":
        (real / name).write_bytes(data)
        (run_dir / "charts").symlink_to(real, target_is_directory=True)
    else:
        (run_dir / "charts").mkdir()
        (run_dir / "charts" / "identical.png").write_bytes(data)
        (run_dir / "charts" / name).symlink_to(run_dir / "charts" / "identical.png")
    with pytest.raises(ServiceError, match="must not be symlinks") as excinfo:
        reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert excinfo.value.status_code == 403
    assert not (run_dir / "summary.md").exists()
    assert not (run_dir / "fact_check.md").exists()


def test_broken_caveats_file_does_not_block_templates_without_caveats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    caveats = tmp_path / "studies/_ci_smoke/limitations.md"
    caveats.symlink_to(tmp_path / "studies/_ci_smoke/study.yaml")
    output = reports.generate_report(ctx, "_ci_smoke", template="leaderboard", run_id="run1")
    assert Path(output["path"]).is_file()
    for template in ("limitations", "hypotheses"):
        with pytest.raises(ServiceError, match="symlink"):
            reports.generate_report(ctx, "_ci_smoke", template=template, run_id="run1")


def test_authored_caveat_numbers_keep_their_sign(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    _write_caveats(
        tmp_path,
        "- The ratio changed by -0.86, then by \u22121.5 and +3; tasks 2-3.\n",
        fingerprint=summary["inputs_fingerprint"],
    )
    output = reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    authored = next(r for r in output["fact_check"] if r["status"] == "authored")["value"]
    assert authored.split(", ") == ["-0.86", "\u22121.5", "+3", "2", "3"]


def test_table_text_cells_escape_pipes_and_line_breaks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    summary_path = tmp_path / "results/_ci_smoke/analysis/summary.json"
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
    # A legacy payload (no mode-grouped summaries) with a label holding a pipe and newline.
    payload.pop("comparison_summaries", None)
    payload["comparisons"] = [
        {
            "id": "C1",
            "a": "A|B",
            "b": "line\nbreak",
            "suite": "quality",
            "diff": 0.1,
            "ci": [0.0, 0.2],
            "n": 2,
            "p_holm": 0.5,
            "verdict": "no|verdict",
        }
    ]
    payload["leaderboard"][0]["label"] = "A|B"
    summary_path.write_text(json.dumps(payload), encoding="utf-8")
    content = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")[
        "content"
    ]
    row = next(line for line in content.splitlines() if line.startswith("| C1 "))
    assert "A\\|B" in row and "line<br>break" in row and "no\\|verdict" in row
    # Exactly the 7 columns of the header: unescaped pipes only between cells.
    assert len(re.findall(r"(?<!\\)\|", row)) == 8
    leader = next(line for line in content.splitlines() if line.startswith("| A\\|B "))
    assert len(re.findall(r"(?<!\\)\|", leader)) == 8


def _fingerprint_at(root: Path, run_id: str | None = "run1") -> str:
    dataset = analysis.load_dataset(
        "_ci_smoke",
        run_id=run_id,
        results_dir=root / "results",
        studies_dir=root / "studies",
        models_dir=root / "models",
    )
    return analysis._inputs_fingerprint(
        dataset, studies_dir=root / "studies", models_dir=root / "models", requested_run_id=run_id
    )


def test_pooled_and_explicit_run_scopes_differ_on_a_one_run_study(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Only run1 exists, so both requests read the same files and infer the same run id.
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    pooled = _fingerprint_at(tmp_path, run_id=None)
    explicit = _fingerprint_at(tmp_path, run_id="run1")
    assert pooled != explicit
    ctx = ServiceContext(root_dir=tmp_path)
    _write_caveats(tmp_path, "- Run-only caveat.\n", fingerprint=explicit)
    # The pooled analysis is a different snapshot: caveats bound to run1 are omitted.
    assert get_analysis(ctx, "_ci_smoke")["inputs_fingerprint"] == pooled
    pooled_report = reports.generate_report(ctx, "_ci_smoke", template="limitations")
    assert "Run-only caveat" not in pooled_report["content"]
    assert "are omitted" in pooled_report["content"]
    # The explicit run1 analysis matches the binding and applies them.
    assert get_analysis(ctx, "_ci_smoke", run_id="run1")["inputs_fingerprint"] == explicit
    run_report = reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    assert "Run-only caveat" in run_report["content"]


def test_inputs_fingerprint_is_independent_of_checkout_location(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = tmp_path / "checkout-a"
    _fixture_root(first)
    moved = tmp_path / "elsewhere" / "checkout-b"
    shutil.copytree(first, moved)
    original = _fingerprint_at(first)
    assert _fingerprint_at(moved) == original
    # Relative and absolute roots give the same digest too.
    monkeypatch.chdir(moved)
    relative = analysis.load_dataset(
        "_ci_smoke",
        run_id="run1",
        results_dir=Path("results"),
        studies_dir=Path("studies"),
        models_dir=Path("models"),
    )
    assert (
        analysis._inputs_fingerprint(
            relative,
            studies_dir=Path("studies"),
            models_dir=Path("models"),
            requested_run_id="run1",
        )
        == original
    )
    # The persisted summary of the moved checkout carries the same fingerprint, so caveats
    # bound to it still apply there.
    ctx = ServiceContext(root_dir=moved)
    assert get_analysis(ctx, "_ci_smoke", run_id="run1")["inputs_fingerprint"] == original


def test_inputs_fingerprint_still_changes_with_data_or_scope(tmp_path: Path) -> None:
    _fixture_root(tmp_path)
    original = _fingerprint_at(tmp_path)
    # A second run: the pooled scope and the other run are different snapshots.
    write_jsonl(
        tmp_path / "results/_ci_smoke/raw/run2/results.jsonl",
        [
            result(label=label, score=0.5).model_copy(
                update={"study": "_ci_smoke", "run_id": "run2"}
            )
            for label in ("A", "B")
        ],
    )
    assert _fingerprint_at(tmp_path) == original
    pooled = _fingerprint_at(tmp_path, run_id=None)
    run2 = _fingerprint_at(tmp_path, run_id="run2")
    assert len({original, pooled, run2}) == 3
    # Changing one raw byte changes the digest.
    raw = tmp_path / "results/_ci_smoke/raw/run1/results.jsonl"
    raw.write_text(raw.read_text(encoding="utf-8").replace('"score":1.0', '"score":0.0'), "utf-8")
    assert _fingerprint_at(tmp_path) != original


def test_cache_hit_after_a_move_records_the_new_source_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = tmp_path / "checkout-a"
    _fixture_root(first)
    monkeypatch.chdir(first)
    original = get_analysis(ServiceContext(root_dir=first), "_ci_smoke", run_id="run1")
    assert all(str(first) in source for source in original["source_files"])
    moved = tmp_path / "elsewhere" / "checkout-b"
    shutil.copytree(first, moved)  # the summary and charts move with it
    shutil.rmtree(first)
    monkeypatch.chdir(moved)
    summary_path = moved / "results/_ci_smoke/analysis/summary.json"
    charts_before = sorted(p.name for p in (summary_path.parent / "charts").iterdir())

    def no_recompute(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a moved checkout with unchanged inputs must hit the cache")

    monkeypatch.setattr(analysis, "analyze_dataset", no_recompute)
    cached = analysis.analyze_study(
        study="_ci_smoke",
        run_id="run1",
        results_dir=moved / "results",
        studies_dir=moved / "studies",
        models_dir=moved / "models",
    )
    expected = [str(moved / "results/_ci_smoke/raw/run1/results.jsonl")]
    # A cache hit (same fingerprint, same statistics), with provenance at the new location,
    # in memory and persisted.
    assert cached["inputs_fingerprint"] == original["inputs_fingerprint"]
    assert cached["leaderboard"] == original["leaderboard"]
    assert cached["source_files"] == expected
    on_disk = json.loads(summary_path.read_text(encoding="utf-8"))
    assert on_disk["source_files"] == expected
    assert {k: v for k, v in on_disk.items() if k != "source_files"} == {
        k: v for k, v in original.items() if k != "source_files"
    }
    assert sorted(p.name for p in (summary_path.parent / "charts").iterdir()) == charts_before


def test_raw_appended_after_parsing_never_lends_its_fingerprint_to_older_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    raw = tmp_path / "results/_ci_smoke/raw/run1/results.jsonl"
    parsed_bytes = raw.read_bytes()
    late = result(label="A", score=0.0, seed=2).model_copy(update={"study": "_ci_smoke"})
    real_load = analysis.load_dataset

    def load_then_runner_appends(*args: Any, **kwargs: Any) -> Any:
        dataset = real_load(*args, **kwargs)
        # The runner appends a valid record after parsing, before fingerprinting.
        with raw.open("a", encoding="utf-8") as handle:
            handle.write(late.model_dump_json() + "\n")
        return dataset

    monkeypatch.setattr(analysis, "load_dataset", load_then_runner_appends)
    kwargs: dict[str, Any] = {
        "study": "_ci_smoke",
        "run_id": "run1",
        "results_dir": tmp_path / "results",
        "studies_dir": tmp_path / "studies",
        "models_dir": tmp_path / "models",
    }
    first = analysis.analyze_study(**kwargs)
    monkeypatch.setattr(analysis, "load_dataset", real_load)
    assert first["total_results"] == 2
    # The fingerprint describes the bytes that were parsed, not the file after the append.
    raw_now = raw.read_bytes()
    raw.write_bytes(parsed_bytes)
    assert first["inputs_fingerprint"] == _fingerprint_at(tmp_path)
    raw.write_bytes(raw_now)
    # So the next ordinary analysis is not a stale cache hit: it includes the late record.
    second = analysis.analyze_study(**kwargs)
    assert second["inputs_fingerprint"] != first["inputs_fingerprint"]
    assert second["total_results"] == 3


@pytest.mark.parametrize(
    ("config", "old", "new"),
    [
        (
            "studies/_ci_smoke/study.yaml",
            'title: "CI Smoke Study (Mock Backend)"',
            'title: "Edited Study Title"',
        ),
        (
            "models/_mock-a.yaml",
            'display_name: "Mock Model A (Thinking)"',
            'display_name: "Edited Model Name"',
        ),
    ],
)
def test_config_edited_after_parsing_never_lends_its_fingerprint_to_older_analysis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: str, old: str, new: str
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    path = tmp_path / config
    parsed_bytes = path.read_bytes()
    assert old in parsed_bytes.decode("utf-8")
    real_load = analysis.load_dataset

    def load_then_config_edited(*args: Any, **kwargs: Any) -> Any:
        dataset = real_load(*args, **kwargs)
        # The study or model YAML changes after it was parsed, before fingerprinting.
        path.write_text(parsed_bytes.decode("utf-8").replace(old, new), encoding="utf-8")
        return dataset

    monkeypatch.setattr(analysis, "load_dataset", load_then_config_edited)
    kwargs: dict[str, Any] = {
        "study": "_ci_smoke",
        "run_id": "run1",
        "results_dir": tmp_path / "results",
        "studies_dir": tmp_path / "studies",
        "models_dir": tmp_path / "models",
    }
    first = analysis.analyze_study(**kwargs)
    monkeypatch.setattr(analysis, "load_dataset", real_load)

    def names(summary: dict[str, Any]) -> tuple[str, str]:
        return summary["title"], summary["models"]["A"]["display_name"]

    assert names(first) == ("CI Smoke Study (Mock Backend)", "Mock Model A (Thinking)")
    # The fingerprint describes the config bytes that were parsed, not the edited file.
    edited = path.read_bytes()
    path.write_bytes(parsed_bytes)
    assert first["inputs_fingerprint"] == _fingerprint_at(tmp_path)
    path.write_bytes(edited)
    # So the next ordinary analysis recomputes with the edited config, not a stale cache hit.
    second = analysis.analyze_study(**kwargs)
    assert second["inputs_fingerprint"] != first["inputs_fingerprint"]
    assert new.split('"')[1] in names(second)


def test_companion_charts_are_immutable_and_old_reports_keep_their_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    first = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    report_dir = Path(first["path"]).parent
    old_links = re.findall(r"\]\((charts/[^)]+)\)", first["content"])
    old_bytes = {link: (report_dir / link).read_bytes() for link in old_links}
    old_report = report_dir / "summary.md"
    saved_old = old_report.read_text(encoding="utf-8")
    # Same summary again: same names, nothing rewritten.
    again = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert re.findall(r"\]\((charts/[^)]+)\)", again["content"]) == old_links
    # New evidence for the same run: different chart files, old ones untouched.
    raw = tmp_path / "results/_ci_smoke/raw/run1/results.jsonl"
    raw.write_text(raw.read_text(encoding="utf-8").replace('"score":0.5', '"score":0.25'), "utf-8")
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    newer = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    new_links = re.findall(r"\]\((charts/[^)]+)\)", newer["content"])
    assert set(new_links) - set(old_links)
    for link, data in old_bytes.items():
        assert (report_dir / link).read_bytes() == data
    # A saved copy of the earlier report still resolves to its own evidence.
    for link in re.findall(r"\]\((charts/[^)]+)\)", saved_old):
        assert (report_dir / link).read_bytes() == old_bytes[link]


def test_tampered_companion_chart_blocks_report_without_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    run_dir = tmp_path / "report/_ci_smoke/run1"
    (run_dir / "charts").mkdir(parents=True)
    tampered = run_dir / "charts" / _chart_file(tmp_path, summary)
    tampered.write_bytes(b"not the checked chart")
    with pytest.raises(ServiceError) as excinfo:
        reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert excinfo.value.status_code == 409
    assert tampered.read_bytes() == b"not the checked chart"
    assert not (run_dir / "summary.md").exists()
    assert not list((run_dir / "charts").glob(".*.tmp"))


def test_concurrent_report_writers_keep_both_fact_sections(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fcntl
    import threading

    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    # A sidecar already exists, so each writer reads it before writing its update.
    reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    sidecar = tmp_path / "report/_ci_smoke/run1/fact_check.md"

    # Deterministic, independent of render time: the first writer to read the sidecar is
    # deliberately held there, inside the lock and mid read-modify-write, until the test
    # thread observes the other writer either blocked on the exclusive publication lock
    # (correct) or reading the sidecar too (no serialization). Both outcomes are reached
    # without timing assumptions. The held writer waits only for the test thread, never for
    # the other writer, and is released in ``finally`` (with timeouts), so the correct
    # critical section cannot deadlock.
    state = threading.Condition()
    readers: list[str] = []
    blocked: list[str] = []
    release_first = threading.Event()
    real_flock = fcntl.flock

    def observed_flock(fd: Any, operation: int) -> None:
        # Report writers take the analysis lock shared; only the publication lock is
        # exclusive here. Probe it without blocking to observe real contention.
        if operation == fcntl.LOCK_EX:
            try:
                real_flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                with state:
                    blocked.append(threading.current_thread().name)
                    state.notify_all()
        real_flock(fd, operation)

    real_capture = reports.read_regular_bytes

    def observed_capture(self: Path, *args: Any, **kwargs: Any) -> bytes:
        if self == sidecar:
            with state:
                readers.append(threading.current_thread().name)
                first = len(readers) == 1
                state.notify_all()
            if first:
                assert release_first.wait(timeout=60)
        return real_capture(self, *args, **kwargs)

    # Every sidecar commit must happen while its writer still holds the publication lock
    # (released only after the write): probe the lock file through a new open file, which
    # conflicts with the writer's flock exactly while that lock is held.
    lock_file = tmp_path / "results/_ci_smoke/analysis/.publish.lock"
    unlocked_commits: list[str] = []
    real_atomic_write_text = _io.atomic_write_text

    def observed_atomic_write_text(path: Path, text: str, *args: Any, **kwargs: Any) -> None:
        if Path(path) == sidecar:
            with lock_file.open("a+") as probe:
                try:
                    real_flock(probe.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    pass  # held by the committing writer, as required
                else:
                    unlocked_commits.append(threading.current_thread().name)
                    real_flock(probe.fileno(), fcntl.LOCK_UN)
        real_atomic_write_text(path, text, *args, **kwargs)

    monkeypatch.setattr(fcntl, "flock", observed_flock)
    monkeypatch.setattr(reports, "read_regular_bytes", observed_capture)
    monkeypatch.setattr(_io, "atomic_write_text", observed_atomic_write_text)
    errors: list[BaseException] = []

    def generate(template: str) -> None:
        try:
            reports.generate_report(ctx, "_ci_smoke", template=template, run_id="run1")
        except BaseException as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [
        threading.Thread(target=generate, args=(template,), name=template)
        for template in ("leaderboard", "summary")
    ]
    for thread in threads:
        thread.start()
    try:
        with state:
            assert state.wait_for(
                lambda: (
                    len(readers) >= 2
                    or (len(readers) == 1 and any(name != readers[0] for name in blocked))
                ),
                timeout=60,
            ), "neither writer reached the sidecar or the lock"
            concurrent_reads = list(readers)
        assert len(concurrent_reads) == 1, (
            f"second writer read the sidecar while the first was mid-update: {concurrent_reads}"
        )
    finally:
        release_first.set()
        for thread in threads:
            thread.join(timeout=60)
    monkeypatch.setattr(reports, "read_regular_bytes", real_capture)
    assert not errors and not any(thread.is_alive() for thread in threads)
    assert unlocked_commits == [], (
        f"sidecar committed after the lock was released: {unlocked_commits}"
    )
    fact = sidecar.read_text(encoding="utf-8")
    for template in ("limitations", "leaderboard", "summary"):
        report = tmp_path / f"report/_ci_smoke/run1/{template}.md"
        digest = hashlib.sha256(report.read_bytes()).hexdigest()
        assert f"## {template}\n\nReport file: `{template}.md` sha256 `{digest}`" in fact


def test_study_validation_uses_the_captured_model_bytes_without_rereading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import crucible.config as config_module

    import analysis.load as load_module

    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    model_file = tmp_path / "models/_mock-a.yaml"
    captured = model_file.read_bytes()
    real_parse = config_module.model_spec_from_text

    def parse_then_edit(text: str, path: Path, *args: Any, **kwargs: Any) -> Any:
        spec = real_parse(text, path, *args, **kwargs)
        if path.name == "_mock-a.yaml":
            # Edited on disk right after the loader captured it: a joint check that read
            # the file again would now see different (here broken) bytes.
            path.write_text("ctx_len: [broken\n", encoding="utf-8")
        return spec

    def no_disk_read(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("study validation read a model file again")

    monkeypatch.setattr(load_module, "model_spec_from_text", parse_then_edit)
    monkeypatch.setattr(config_module, "load_model_spec", no_disk_read)
    dataset = analysis.load_dataset(
        "_ci_smoke",
        run_id="run1",
        results_dir=tmp_path / "results",
        studies_dir=tmp_path / "studies",
        models_dir=tmp_path / "models",
    )
    # Validation, metadata and fingerprint all come from the one captured read.
    assert dataset.config_contents["models/_mock-a.yaml"] == captured
    assert dataset.models["A"]["display_name"] == "Mock Model A (Thinking)"


def test_captured_too_small_ctx_len_fails_joint_validation_even_if_restored_on_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import crucible.config as config_module

    import analysis.load as load_module
    from analysis.load import AnalysisError

    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    study_file = tmp_path / "studies/_ci_smoke/study.yaml"
    study_file.write_text(
        study_file.read_text(encoding="utf-8").replace(
            "suite_options:\n",
            "suite_options:\n  s3_longctx:\n    lengths: [4096]\n    max_tokens_budget: 2048\n",
        ),
        encoding="utf-8",
    )
    model_file = tmp_path / "models/_mock-a.yaml"
    valid = model_file.read_text(encoding="utf-8")
    assert "ctx_len: 8192" in valid

    def load() -> Any:
        return analysis.load_dataset(
            "_ci_smoke",
            run_id="run1",
            results_dir=tmp_path / "results",
            studies_dir=tmp_path / "studies",
            models_dir=tmp_path / "models",
        )

    # Control: 8192 >= 4096 + 2048, the study is valid.
    assert load().models["A"]["id"] == "_mock-a"

    real_parse = config_module.model_spec_from_text

    def capture_then_restore(text: str, path: Path, *args: Any, **kwargs: Any) -> Any:
        spec = real_parse(text, path, *args, **kwargs)
        if path.name == "_mock-a.yaml":
            # Captured with ctx_len 4096; the file is valid again right after the read.
            path.write_text(valid, encoding="utf-8")
        return spec

    model_file.write_text(valid.replace("ctx_len: 8192", "ctx_len: 4096"), encoding="utf-8")
    monkeypatch.setattr(load_module, "model_spec_from_text", capture_then_restore)
    with pytest.raises(AnalysisError, match="exceeds min model ctx_len=4096"):
        load()
    assert model_file.read_text(encoding="utf-8") == valid  # the disk now says 8192


def test_summary_records_its_version_and_requested_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    scoped = get_analysis(ctx, "_ci_smoke", run_id="run1")
    assert scoped["analysis_version"] == analysis.ANALYSIS_VERSION
    assert scoped["requested_scope"] == {"kind": "run", "run_id": "run1"}
    # A pooled analysis of a one-run study: the data come from run1, the scope is pooled.
    pooled = get_analysis(ctx, "_ci_smoke")
    assert pooled["run_id"] == "run1"
    assert pooled["requested_scope"] == {"kind": "pooled"}
    on_disk = json.loads(
        (tmp_path / "results/_ci_smoke/analysis/summary.json").read_text(encoding="utf-8")
    )
    assert on_disk["requested_scope"] == {"kind": "pooled"}
    assert on_disk["analysis_version"] == analysis.ANALYSIS_VERSION


def test_run_scoped_report_refuses_a_pooled_analysis_before_applying_caveats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    pooled = get_analysis(ctx, "_ci_smoke")
    _write_caveats(tmp_path, "Pooled-only caveat.\n", fingerprint=pooled["inputs_fingerprint"])
    # Same data, same inferred run id, but the export asks for run1: refused, nothing written.
    with pytest.raises(ServiceError, match="requested for all runs pooled") as excinfo:
        reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    assert excinfo.value.status_code == 409
    assert not (tmp_path / "report/_ci_smoke/run1").exists()
    # The pooled report applies the caveats bound to the pooled analysis.
    pooled_report = reports.generate_report(ctx, "_ci_smoke", template="limitations")
    assert "Pooled-only caveat." in pooled_report["content"]
    # Explicit run -> its own scope and fingerprint: the pooled caveats are not applied.
    scoped = get_analysis(ctx, "_ci_smoke", run_id="run1")
    assert scoped["inputs_fingerprint"] != pooled["inputs_fingerprint"]
    scoped_report = reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    assert "Pooled-only caveat." not in scoped_report["content"]


@pytest.mark.parametrize("version", [None, "wp6-analysis-v11", "wp6-analysis-v12", "not-a-version"])
def test_reports_do_not_claim_the_current_method_for_unknown_analysis_versions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str | None
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    current = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert "task-cluster sign-flip" in current["content"]
    assert "Inference method not recorded" not in current["content"]
    summary_path = tmp_path / "results/_ci_smoke/analysis/summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary.pop("requested_scope")
    summary.pop("analysis_version")
    if version is not None:
        summary["analysis_version"] = version
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    # Strict run-scoped export: the scope is unknown, so it is refused with a rerun command.
    with pytest.raises(ServiceError, match="does not record its requested scope") as excinfo:
        reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert excinfo.value.status_code == 409
    assert "crucible analyze --study _ci_smoke --run-id run1 --force" in str(excinfo.value)
    for template in ("summary", "limitations"):
        legacy = reports.generate_report(ctx, "_ci_smoke", template=template)
        content = legacy["content"]
        assert "task-cluster" not in content, template
        if version is None:
            assert "does not record its analysis version" in content, template
            assert "may have used a pair-level" in content or "may have treated" in content
        else:
            # A recorded but unrecognized version (older or future): no claim about its age.
            assert f"`{version}`, which this Crucible does not recognize" in content, template
            assert "may have" not in content and "predates" not in content, template
        # Pooled request with no recorded scope: the pooled rerun command.
        assert "`crucible analyze --study _ci_smoke --force`" in content, template

    # A recorded run scope with an unrecognized version: the rerun command keeps the run.
    summary["requested_scope"] = {"kind": "run", "run_id": "run1"}
    summary["analysis_version"] = version or "wp6-analysis-v999"
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    scoped = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert "`crucible analyze --study _ci_smoke --run-id run1 --force`" in scoped["content"]


def test_hypotheses_point_to_generating_limitations_for_the_same_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    _write_caveats(tmp_path, "- Bound elsewhere.\n", fingerprint="b" * 64)
    output = reports.generate_report(ctx, "_ci_smoke", template="hypotheses", run_id="run1")
    assert (
        "generate the limitations template for the same analysis: "
        "`crucible report --study _ci_smoke --template limitations --run-id run1`"
    ) in output["content"]
    assert "See the limitations report" not in output["content"]


PUBLICATIONS = REPO_ROOT / "docs/publications/quantduel"


def _published_quantduel() -> Path:
    """The single reviewed QuantDuel publication folder (outside the runtime report root)."""
    folders = [p for p in PUBLICATIONS.iterdir() if p.is_dir()]
    assert len(folders) == 1, folders
    return folders[0]


def test_runtime_report_root_tracks_only_templates() -> None:
    import subprocess

    try:
        output = subprocess.run(
            ["git", "ls-files", "-z", "--", "report"],
            cwd=REPO_ROOT,
            capture_output=True,
            check=True,
        ).stdout
        listed = [
            path.decode("utf-8", errors="surrogateescape") for path in output.split(b"\0") if path
        ]
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    assert listed, "expected tracked report templates"
    # Every report/<study>/<run>/ path (charts, latest, release ...) is a legal runtime
    # destination, so no curated file may be tracked there.
    assert [
        path for path in output.split(b"\0") if path and not path.startswith(b"report/templates/")
    ] == []


def test_published_quantduel_generation_is_self_consistent() -> None:
    folder = _published_quantduel()
    summary = (folder / "summary.md").read_text(encoding="utf-8")
    match = re.search(r"\*\*Inputs fingerprint:\*\* `([0-9a-f]{64})`", summary)
    assert match is not None
    assert folder.name == f"analysis-{match.group(1)[:12]}"
    fact_check = (folder / "fact_check.md").read_text(encoding="utf-8")
    recorded = dict(re.findall(r"Report file: `([^`]+)` sha256 `([0-9a-f]{64})`", fact_check))
    chart_digests = dict(
        re.findall(r"^- `(charts/[^`]+)` sha256 `([0-9a-f]{64})`$", fact_check, re.M)
    )
    assert chart_digests
    for name in ("summary.md", "hypotheses.md", "limitations.md", "leaderboard.md"):
        data = (folder / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == recorded[name], name
        for link in re.findall(r"\]\((charts/[^)\s]+)\)", data.decode("utf-8")):
            assert (folder / link).is_file(), (name, link)
            # The full digest the generation recorded for this companion chart.
            assert (
                hashlib.sha256((folder / link).read_bytes()).hexdigest() == chart_digests[link]
            ), (name, link)
    caveats_bound, _ = reports.split_caveats_binding(
        (REPO_ROOT / "studies/quantduel" / reports.STUDY_CAVEATS_FILENAME).read_text(
            encoding="utf-8"
        )
    )
    assert caveats_bound == match.group(1)
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    rel = folder.relative_to(REPO_ROOT).as_posix()
    assert f"{rel}/summary.md" in readme and f"{rel}/figures/suite_scores.png" in readme
    assert (folder / "figures/suite_scores.png").is_file()
    assert "report/quantduel/" not in readme


def test_published_quantduel_is_labelled_as_a_historical_v14_generation() -> None:
    """The reviewed folder predates the evidence payload and v15: kept as reviewed and
    disclosed as historical, never presented as a current-format generation."""
    folder = _published_quantduel()
    from analysis import ANALYSIS_VERSION, CURRENT_METHOD_VERSIONS

    assert ANALYSIS_VERSION == "wp6-analysis-v15"
    assert {"wp6-analysis-v13", "wp6-analysis-v14", ANALYSIS_VERSION} == CURRENT_METHOD_VERSIONS
    fact_check = (folder / "fact_check.md").read_text(encoding="utf-8")
    assert evidence.PAYLOAD_FENCE not in fact_check
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "**Historical publication.**" in readme
    assert (
        "`wp6-analysis-v14`" in readme and "cannot bundle reports in the earlier format" in readme
    )


def test_report_generation_never_writes_a_published_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    published = tmp_path / "docs/publications/_ci_smoke/analysis-x"
    published.mkdir(parents=True)
    (published / "summary.md").write_text("reviewed\n", encoding="utf-8")
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    get_analysis(ctx, "_ci_smoke")
    reports.generate_report(ctx, "_ci_smoke", template="summary")
    assert (published / "summary.md").read_text(encoding="utf-8") == "reviewed\n"
    assert sorted(p.name for p in published.iterdir()) == ["summary.md"]


def _payload_base() -> dict[str, Any]:
    fingerprint = "a" * 64
    return {
        "format": evidence.EVIDENCE_FORMAT,
        "study": "s",
        "template": "limitations",
        "report": "limitations.md",
        "output": "run1",
        "requested_scope": {"kind": "run", "run_id": "run1"},
        "run_id": "run1",
        "inputs_fingerprint": fingerprint,
        "analysis_version": "v",
        "report_body_sha256": "e" * 64,
        "template_sources": {"limitations.md.j2": "b" * 64},
        "caveats": {
            "source_sha256": "c" * 64,
            "bound_inputs_fingerprint": fingerprint,
            "status": "applied",
        },
        "facts": [
            {
                "claim": "Study-specific caveats",
                "source": "x",
                "value": "v",
                "expected": "v",
                "status": "applied",
            },
            {
                "claim": "fp",
                "source": "/inputs_fingerprint",
                "value": fingerprint,
                "expected": fingerprint,
                "status": "match",
            },
            {
                "claim": "run",
                "source": "/run_id",
                "value": "run1",
                "expected": "run1",
                "status": "match",
            },
        ],
        "inventory": [{"path": "charts/speed-" + "d" * 16 + ".png", "sha256": "d" * 64}],
    }


def test_generation_marker_covers_statuses_caveat_source_and_chart_inventory() -> None:
    """The marker is the SHA-256 of the canonical payload, which holds every input that
    distinguishes a generation: a change to any of them is a different marker."""
    base = _payload_base()
    raw = evidence.canonical_bytes(base)
    assert evidence.parse_payload(raw) == base
    marker = hashlib.sha256(raw).hexdigest()
    assert hashlib.sha256(evidence.canonical_bytes(_payload_base())).hexdigest() == marker

    def variant(change: Any) -> dict[str, Any]:
        payload = _payload_base()
        change(payload)
        return payload

    variants = [
        lambda p: p["facts"][0].update(status="omitted"),
        lambda p: p["caveats"].update(source_sha256="f" * 64),
        lambda p: p["inventory"].__setitem__(
            0, {"path": p["inventory"][0]["path"], "sha256": "d" * 16 + "0" * 48}
        ),
        lambda p: p.update(inventory=[]),
        lambda p: p.update(requested_scope=None, output="latest"),
        lambda p: p.update(template_sources={"limitations.md.j2": "0" * 64}),
        lambda p: p.update(report_body_sha256="0" * 64),
        lambda p: p.update(analysis_version=None),
    ]
    for change in variants:
        payload = variant(change)
        raw_variant = evidence.canonical_bytes(payload)
        evidence.validate_payload(payload)  # each variant is itself a valid payload
        assert hashlib.sha256(raw_variant).hexdigest() != marker


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b'{"a":NaN}', "non-JSON constant"),
        (b'{"a":Infinity}', "non-JSON constant"),
        (b'{"a":1,"a":2}', "repeats the key"),
        (b'{"b":1, "a":2}', "canonical"),
        (b"[]", "required fields"),
    ],
)
def test_payload_parser_refuses_non_strict_or_non_canonical_json(raw: bytes, message: str) -> None:
    with pytest.raises(evidence.EvidenceError, match=message):
        evidence.parse_payload(raw)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda p: p.update(extra=1), "required fields"),
        (lambda p: p.update(format="crucible-report-evidence/0"), "unknown format"),
        (lambda p: p["facts"][0].update(status="mismatch"), "unchecked fact row"),
        (lambda p: p["facts"].pop(1), "lacks a checked provenance row"),
        (lambda p: p["facts"][2].update(value="run2"), "disagrees with its provenance"),
        (lambda p: p.update(output="latest"), "contradictory run-scope"),
        (lambda p: p.update(requested_scope={"kind": "pooled"}), "run report folder"),
        (lambda p: p.update(requested_scope={"kind": "run"}), "invalid requested scope"),
        (lambda p: p.update(inputs_fingerprint="A" * 64), "inputs fingerprint"),
        (lambda p: p.update(analysis_version=""), "invalid analysis version"),
        (
            lambda p: p["caveats"].update(bound_inputs_fingerprint="0" * 64),
            "bound to another analysis",
        ),
        (lambda p: p["inventory"].append(p["inventory"][0]), "duplicated or unsorted"),
        (lambda p: p.update(template_sources={}), "template-source digests"),
    ],
)
def test_payload_rules_refuse_inconsistent_payloads(change: Any, message: str) -> None:
    payload = _payload_base()
    evidence.validate_payload(payload)  # control
    change(payload)
    with pytest.raises(evidence.EvidenceError, match=message):
        evidence.validate_payload(payload)


def test_summary_states_the_direction_reason_only_after_both_gates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    content = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")[
        "content"
    ]
    assert (
        "when a row passes both the CI and Holm gates but the two favor different models, the "
        "direction is withheld and the verdict cell gives that reason, while a row that has a "
        "CI but fails either gate is reported as no significant difference with no reason. A "
        "row without a CI (no matched pairs, or a single task cluster, where resampling cannot "
        "vary) is reported as insufficient data: the CI gate cannot be evaluated, so this is "
        "not evidence of no difference"
    ) in content
    # C12 oracle: the smoke fixture has one task per suite, so its suite rows have no CI and
    # are insufficient_data; they are rendered as such, never as no significant difference.
    summary = json.loads(
        (tmp_path / "results/_ci_smoke/analysis/summary.json").read_text(encoding="utf-8")
    )
    verdicts = {
        row["verdict"]
        for rows in summary["comparison_summaries"].values()
        for comparison in rows
        for row in comparison["rows"]
        if row.get("kind") == "suite"
    }
    assert verdicts == {"insufficient_data"}


# --- PR8 correction: provenance shapes, scope, template capture and payload privacy ---

_TEMPLATE_IDS = ("summary", "leaderboard", "hypotheses", "limitations", "blog")


def _report_tree(root: Path) -> dict[str, bytes]:
    base = root / "report"
    return (
        {
            str(path.relative_to(root)): path.read_bytes()
            for path in sorted(base.rglob("*"))
            if path.is_file() and "templates" not in path.parts
        }
        if base.exists()
        else {}
    )


def _rewrite_summary(root: Path, change: Any) -> None:
    path = root / "results/_ci_smoke/analysis/summary.json"
    summary = json.loads(path.read_text(encoding="utf-8"))
    change(summary)
    path.write_text(json.dumps(summary), encoding="utf-8")


_MALFORMED = [
    ("inputs_fingerprint", None, "no valid inputs fingerprint"),
    ("inputs_fingerprint", "not-a-sha256", "no valid inputs fingerprint"),
    ("inputs_fingerprint", "A" * 64, "no valid inputs fingerprint"),
    ("inputs_fingerprint", "a" * 63, "no valid inputs fingerprint"),
    ("inputs_fingerprint", "a" * 65, "no valid inputs fingerprint"),
    ("inputs_fingerprint", "g" * 64, "no valid inputs fingerprint"),
    ("inputs_fingerprint", "", "no valid inputs fingerprint"),
    ("inputs_fingerprint", ["a" * 64], "no valid inputs fingerprint"),
    ("inputs_fingerprint", 7, "no valid inputs fingerprint"),
    ("analysis_version", None, "invalid analysis version"),
    ("analysis_version", [], "invalid analysis version"),
    ("analysis_version", {}, "invalid analysis version"),
    ("analysis_version", 15, "invalid analysis version"),
    ("analysis_version", True, "invalid analysis version"),
    ("analysis_version", "", "invalid analysis version"),
    ("analysis_version", "v 15", "invalid analysis version"),
    ("analysis_version", "x" * 129, "invalid analysis version"),
    ("requested_scope", None, "invalid requested scope"),
    ("requested_scope", "pooled", "invalid requested scope"),
    ("requested_scope", {"kind": "pooled", "extra": 1}, "invalid requested scope"),
    ("requested_scope", {"kind": "run"}, "invalid requested scope"),
    ("requested_scope", {"kind": "run", "run_id": "../x"}, "invalid requested scope"),
    ("requested_scope", {"kind": "all"}, "invalid requested scope"),
    ("run_id", 5, "invalid run id"),
    ("run_id", "../escape", "invalid run id"),
]


@pytest.mark.parametrize(("field", "value", "message"), _MALFORMED)
@pytest.mark.parametrize("scope", ["run", "pooled"])
def test_malformed_provenance_is_refused_before_any_render_or_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scope: str,
    field: str,
    value: Any,
    message: str,
) -> None:
    """C02/C04: every malformed provenance shape is a typed 409 with the rerun command of
    the validated request, for all five templates and both scopes, and writes nothing."""
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    run_id = "run1" if scope == "run" else None
    get_analysis(ctx, "_ci_smoke", run_id=run_id)
    # Control: the valid summary generates.
    reports.generate_report(ctx, "_ci_smoke", template="summary", run_id=run_id)
    _rewrite_summary(tmp_path, lambda summary: summary.__setitem__(field, value))
    before = _report_tree(tmp_path)
    rerun = "crucible analyze --study _ci_smoke" + (" --run-id run1" if run_id else "") + " --force"
    rendered: list[str] = []

    def record_read(path: Path) -> bytes:
        rendered.append(path.name)
        return path.read_bytes()

    monkeypatch.setattr(reports, "_read_template_bytes", record_read)
    for template in _TEMPLATE_IDS:
        with pytest.raises(ServiceError, match=message) as excinfo:
            reports.generate_report(ctx, "_ci_smoke", template=template, run_id=run_id)
        assert excinfo.value.status_code == 409, template
        assert rerun in str(excinfo.value), template
    assert rendered == []  # refused before any template was read
    assert _report_tree(tmp_path) == before


def test_contradictory_run_identities_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    _rewrite_summary(
        tmp_path, lambda s: s.__setitem__("requested_scope", {"kind": "run", "run_id": "run2"})
    )
    with pytest.raises(ServiceError, match="contradictory run identities") as excinfo:
        reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert excinfo.value.status_code == 409


def test_absent_version_is_legacy_but_present_null_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke")
    _rewrite_summary(tmp_path, lambda s: s.pop("analysis_version"))
    legacy = reports.generate_report(ctx, "_ci_smoke", template="summary")
    assert "does not record its analysis version" in legacy["content"]
    payload = _section_payload(tmp_path / "report/_ci_smoke/latest", "summary")
    assert payload["analysis_version"] is None
    _rewrite_summary(tmp_path, lambda s: s.__setitem__("analysis_version", None))
    with pytest.raises(ServiceError, match="invalid analysis version") as excinfo:
        reports.generate_report(ctx, "_ci_smoke", template="summary")
    assert excinfo.value.status_code == 409


def _section_payload(folder: Path, template: str) -> dict[str, Any]:
    text = (folder / "fact_check.md").read_text(encoding="utf-8")
    section = text.split(f"## {template}\n\n", 1)[1].split("\n## ", 1)[0]
    return evidence.parse_payload(evidence.section_payload(section.strip() + "\n"))


def test_pooled_request_against_a_run_scoped_analysis_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P4: a latest/pooled report from an analysis requested for one run is refused with
    both recovery commands; the run report of the same analysis is the control."""
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    for template in _TEMPLATE_IDS:
        with pytest.raises(ServiceError, match="not all runs pooled") as excinfo:
            reports.generate_report(ctx, "_ci_smoke", template=template)
        assert excinfo.value.status_code == 409
        assert "crucible analyze --study _ci_smoke --force" in str(excinfo.value)
        assert "--run-id run1" in str(excinfo.value)
    assert not (tmp_path / "report/_ci_smoke/latest").exists()
    assert reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")


@pytest.mark.parametrize("template", _TEMPLATE_IDS)
def test_legacy_pooled_analysis_without_a_scope_is_disclosed_not_inferred(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, template: str
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    summary = get_analysis(ctx, "_ci_smoke")
    # A one-run study: the pooled analysis has a source run id, which is not a scope.
    assert summary["run_id"] == "run1"
    recorded = reports.generate_report(ctx, "_ci_smoke", template=template)
    assert "Scope not recorded" not in recorded["content"]
    _rewrite_summary(tmp_path, lambda s: s.pop("requested_scope"))
    legacy = reports.generate_report(ctx, "_ci_smoke", template=template)
    assert "**Scope not recorded.**" in legacy["content"]
    assert "`crucible analyze --study _ci_smoke --force`" in legacy["content"]
    payload = _section_payload(tmp_path / "report/_ci_smoke/latest", template)
    assert payload["requested_scope"] is None and payload["output"] == "latest"
    # Never inferred from run_id: the scope is not presented as run run1 (the blog may still
    # name run1 as the run whose records the analysis read, which is true).
    assert "requested for run" not in legacy["content"]
    assert "describes run `run1`" not in legacy["content"]


def test_omission_notice_names_the_requested_scope_not_the_source_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C06: a pooled analysis of a one-run study has run_id run1; an omitted-caveat notice
    names the requested pooled scope (and an explicit run scope by its id)."""
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    pooled = get_analysis(ctx, "_ci_smoke")
    assert pooled["run_id"] == "run1"
    _write_caveats(tmp_path, "- Other snapshot caveat.\n", fingerprint="0" * 64)
    for template in ("limitations", "summary", "blog"):
        content = reports.generate_report(ctx, "_ci_smoke", template=template)["content"]
        assert "this report's analysis (all runs pooled) has inputs fingerprint" in content
        assert "this report's analysis (run `run1`)" not in content, template
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    scoped = reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    assert "this report's analysis (run `run1`) has inputs fingerprint" in scoped["content"]
    # A legacy pooled analysis without a recorded scope: the notice says so.
    get_analysis(ctx, "_ci_smoke")
    _rewrite_summary(tmp_path, lambda s: s.pop("requested_scope"))
    legacy = reports.generate_report(ctx, "_ci_smoke", template="limitations")["content"]
    assert "this report's analysis (an unrecorded scope) has inputs fingerprint" in legacy


def _copy_templates(root: Path) -> Path:
    templates = root / "report/templates"
    shutil.copytree(REPO_ROOT / "report/templates", templates)
    return templates


def test_templates_and_native_includes_are_read_once_and_hashed_as_compiled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C07: every template (include_file and native, repeated includes) is read once per
    generation; a file replaced after its first read changes neither the render nor the
    recorded digest."""
    _fixture_root(tmp_path)
    templates = _copy_templates(tmp_path)
    original_part = b"Native include part ORIGINAL.\n"
    (templates / "part.md.j2").write_bytes(original_part)
    summary_j2 = templates / "summary.md.j2"
    summary_j2.write_text(
        summary_j2.read_text(encoding="utf-8")
        + '\n{% include "part.md.j2" %}\n{% include "part.md.j2" %}\n',
        encoding="utf-8",
    )
    original_summary = summary_j2.read_bytes()
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    reads: list[str] = []
    real = reports._read_template_bytes

    def read_then_replace(path: Path) -> bytes:
        data = real(path)
        reads.append(path.name)
        # Another writer replaces the file right after this read.
        path.write_bytes(data.replace(b"ORIGINAL", b"REPLACED") + b"\nREPLACED\n")
        return data

    monkeypatch.setattr(reports, "_read_template_bytes", read_then_replace)
    content = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")[
        "content"
    ]
    assert sorted(reads) == sorted(set(reads))  # each name once
    assert {
        "summary.md.j2",
        "part.md.j2",
        "leaderboard.md.j2",
        "hypotheses.md.j2",
        "limitations.md.j2",
    } <= set(reads)
    assert content.count("Native include part ORIGINAL.") == 2
    assert "REPLACED" not in content
    payload = _section_payload(tmp_path / "report/_ci_smoke/run1", "summary")
    sources = payload["template_sources"]
    assert sources["part.md.j2"] == hashlib.sha256(original_part).hexdigest()
    assert sources["summary.md.j2"] == hashlib.sha256(original_summary).hexdigest()
    assert set(sources) == set(reads)


def test_packaged_templates_are_read_once_per_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a local report/templates folder, the packaged templates are used, through
    the same once-per-name capture."""
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    folder = reports._template_dir(ctx)
    assert not str(folder).startswith(str(tmp_path))
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    reads: list[Path] = []
    real = reports._read_template_bytes

    def record_read(path: Path) -> bytes:
        reads.append(path)
        return real(path)

    monkeypatch.setattr(reports, "_read_template_bytes", record_read)
    reports.generate_report(ctx, "_ci_smoke", template="blog", run_id="run1")
    names = [path.name for path in reads]
    assert len(names) == len(set(names)) and "blog.md.j2" in names
    assert all(path.parent == folder for path in reads)
    payload = _section_payload(tmp_path / "report/_ci_smoke/run1", "blog")
    assert payload["template_sources"] == {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in reads
    }


def test_non_finite_fact_values_are_refused_before_any_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    real_fact_rows = reports._fact_rows
    for bad in (float("nan"), float("inf"), object()):
        monkeypatch.setattr(
            reports,
            "_fact_rows",
            lambda *args, bad=bad: [
                *real_fact_rows(*args),
                {"claim": "c", "source": "/x", "value": bad, "expected": bad, "status": "match"},
            ],
        )
        before = _report_tree(tmp_path)
        with pytest.raises(ServiceError, match="not finite JSON") as excinfo:
            reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
        assert excinfo.value.status_code == 409
        assert _report_tree(tmp_path) == before


def test_private_canary_text_never_enters_the_payload_or_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P10: source text is represented by digests only. A canary in the caveat source (an
    omitted snapshot caveat), a template comment and a raw prompt never reaches the payload,
    fact_check.md or a bundle manifest."""
    canary = "PRIVATE-SEED-CANARY-5f2c9e"
    shutil.copytree(REPO_ROOT / "models", tmp_path / "models")
    shutil.copytree(REPO_ROOT / "studies", tmp_path / "studies")
    records = [
        result(label=label, score=score).model_copy(
            update={"study": "_ci_smoke", "meta": {"canary": f"{canary} prompt"}}
        )
        for label, score in (("A", 1.0), ("B", 0.5))
    ]
    raw_path = tmp_path / "results/_ci_smoke/raw/run1/results.jsonl"
    write_jsonl(raw_path, records)
    assert canary in raw_path.read_text(encoding="utf-8")
    templates = _copy_templates(tmp_path)
    limitations = templates / "limitations.md.j2"
    limitations.write_text(
        "{# " + canary + " #}\n" + limitations.read_text(encoding="utf-8"), encoding="utf-8"
    )
    _write_caveats(tmp_path, f"- {canary} caveat.\n", fingerprint="0" * 64)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    for template in _TEMPLATE_IDS:
        reports.generate_report(ctx, "_ci_smoke", template=template, run_id="run1")
    folder = tmp_path / "report/_ci_smoke/run1"
    assert canary not in (folder / "fact_check.md").read_text(encoding="utf-8")
    for template in _TEMPLATE_IDS:
        raw = evidence.canonical_bytes(_section_payload(folder, template)).decode()
        assert canary not in raw, template


def _rename_suite_rows(summary: dict[str, Any], name: str) -> None:
    for rows in summary["comparison_summaries"].values():
        for comparison in rows:
            for row in comparison["rows"]:
                if row.get("kind", "suite") == "suite" and row is not comparison["rows"][0]:
                    row["metric"] = name
                    if "suite" in row:
                        row["suite"] = name


def test_summary_rows_use_identity_not_metric_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C03: a suite row whose metric equals the overall metric keeps its own label and
    claim; a v13/v14 summary without kind/suite (overall row first) renders the same."""
    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    _rewrite_summary(tmp_path, lambda s: _rename_suite_rows(s, "crucible_score"))
    current = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    table_rows = [
        line for line in current["content"].splitlines() if line.startswith("| crucible_score")
    ]
    assert any(line.startswith("| crucible_score (overall) |") for line in table_rows)
    assert any(line.startswith("| crucible_score |") for line in table_rows)
    claims = [row["claim"] for row in current["fact_check"]]
    assert "C1 [pooled] overall difference" in claims
    assert "C1 [pooled] suite crucible_score difference" in claims
    assert len(claims) == len(set((row["claim"], row["source"]) for row in current["fact_check"]))

    # Legacy fallback: the same summary without the v15 identity fields.
    def strip(summary: dict[str, Any]) -> None:
        summary["analysis_version"] = "wp6-analysis-v14"
        for rows in summary["comparison_summaries"].values():
            for comparison in rows:
                for row in comparison["rows"]:
                    row.pop("kind", None)
                    row.pop("suite", None)

    _rewrite_summary(tmp_path, strip)
    legacy = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")

    def table(content: str) -> list[str]:
        return [line for line in content.splitlines() if line.startswith("| crucible_score")]

    assert table(legacy["content"]) == table(current["content"])
    assert [r["claim"] for r in legacy["fact_check"] if r["claim"].startswith("C1 ")] == [
        r["claim"] for r in current["fact_check"] if r["claim"].startswith("C1 ")
    ]
