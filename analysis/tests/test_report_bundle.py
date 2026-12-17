"""Tests for scripts/report_bundle.py: share one report with only its own linked files."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import sys
import tarfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from crucible.service import ServiceContext, ServiceError, reports
from crucible.service.analysis import get_analysis

from .conftest import result, write_jsonl

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "report_bundle_tool", REPO_ROOT / "scripts" / "report_bundle.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


bundle_tool = _load_script()


def _bundle(root: Path, report: str, out: Path, *, expected: str | None = None) -> Path:
    """Bundle as a publisher would: with the digest of the report as reviewed, which is
    here the file as it is right now (read with open(), not Path.read_bytes, so tests that
    hook Path.read_bytes see only the bundler's own reads)."""
    path = Path(report) if Path(report).is_absolute() else root / report
    if expected is None:
        with open(path, "rb") as handle:
            expected = hashlib.sha256(handle.read()).hexdigest()
    created: Path = bundle_tool.create_bundle(root, report, out, expected_report_sha256=expected)
    return created


def _summary_report(root: Path) -> tuple[Path, dict[str, object]]:
    shutil.copytree(REPO_ROOT / "models", root / "models")
    shutil.copytree(REPO_ROOT / "studies", root / "studies")
    write_jsonl(
        root / "results/_ci_smoke/raw/run1/results.jsonl",
        [
            result(label="A", score=1.0).model_copy(update={"study": "_ci_smoke"}),
            result(label="B", score=0.5).model_copy(update={"study": "_ci_smoke"}),
        ],
    )
    ctx = ServiceContext(root_dir=root)
    summary = get_analysis(ctx, "_ci_smoke", run_id="run1")
    output = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    return Path(output["path"]), summary


def _members(archive: Path) -> dict[str, bytes]:
    with tarfile.open(archive, "r:gz") as tar:
        return {
            member.name: tar.extractfile(member).read()  # type: ignore[union-attr]
            for member in tar.getmembers()
        }


def test_bundle_holds_only_the_report_its_links_and_its_own_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, summary = _summary_report(tmp_path)
    folder = report.parent
    # Left in the same folder by earlier reports: another template's output and a retained
    # companion chart of an earlier (for example pooled private) analysis.
    (folder / "leaderboard.md").write_text("# other report\n", encoding="utf-8")
    stale = folder / "charts" / "suite_scores-0000000000000000.png"
    stale.write_bytes(b"earlier private aggregate chart")
    linked = bundle_tool.local_links(report.read_text(encoding="utf-8"))
    assert linked and all(link.startswith("charts/") for link in linked)

    out = _bundle(tmp_path, "report/_ci_smoke/run1/summary.md", tmp_path / "share.tgz")
    members = _members(out)
    prefix = "_ci_smoke-run1-summary/"
    assert set(members) == {
        prefix + name for name in ["summary.md", "FACT_CHECK.md", "MANIFEST.json", *linked]
    }
    assert prefix + "charts/suite_scores-0000000000000000.png" not in members
    assert prefix + "leaderboard.md" not in members
    assert members[prefix + "summary.md"] == report.read_bytes()
    for link in linked:
        assert members[prefix + link] == (folder / link).read_bytes()
    fact = members[prefix + "FACT_CHECK.md"].decode()
    assert fact.startswith("# Fact Check\n\n## summary\n") and "## leaderboard" not in fact
    manifest = json.loads(members[prefix + "MANIFEST.json"])
    assert manifest["report"] == "_ci_smoke/run1/summary.md"
    # Provenance comes from the checked provenance rows the generator adds to every
    # section, not from whichever facts the template displays: the full fingerprint even
    # though the run-scoped summary template shows only the run id.
    assert manifest["run_id"] == summary["run_id"] == "run1"
    assert manifest["inputs_fingerprint"] == summary["inputs_fingerprint"]
    assert len(manifest["inputs_fingerprint"]) == 64
    assert set(manifest) == {"report", "template", "run_id", "inputs_fingerprint", "files"}
    assert manifest["files"] == {
        name[len(prefix) :]: hashlib.sha256(data).hexdigest()
        for name, data in members.items()
        if not name.endswith("MANIFEST.json")
    }
    # Written once: an existing archive is never replaced.
    with pytest.raises(bundle_tool.BundleError, match="already exists"):
        _bundle(tmp_path, "report/_ci_smoke/run1/summary.md", out)


def _regenerate(report: Path, new_text: str, *, rebind: bool = True) -> None:
    """Write ``new_text`` as the report; with ``rebind``, update its fact-check digest too,
    as a complete generation would (without it, the generation was interrupted)."""
    os.chmod(report, 0o644)
    # A generation always ends with its marker: keep an existing marker line last.
    marker = re.search(r"<!-- crucible-generation-sha256: [0-9a-f]{64} -->\n", new_text)
    if marker is not None:
        new_text = new_text.replace(marker.group(0), "", 1)
        new_text = (new_text if new_text.endswith("\n") else new_text + "\n") + marker.group(0)
    report.write_text(new_text, encoding="utf-8")
    if rebind:
        fact = report.parent / "fact_check.md"
        digest = hashlib.sha256(report.read_bytes()).hexdigest()
        text = fact.read_text(encoding="utf-8")
        old = re.search(rf"Report file: `{report.name}` sha256 `([0-9a-f]{{64}})`", text)
        assert old is not None
        fact.write_text(text.replace(old.group(1), digest), encoding="utf-8")


def _relink(report: Path, target: str) -> None:
    text = report.read_text(encoding="utf-8")
    first = bundle_tool.local_links(text)[0]
    _regenerate(report, text.replace(f"]({first})", f"]({target})", 1))


@pytest.mark.parametrize(
    ("target", "message"),
    [
        ("../../other/run1/summary.md", "evidence inventory"),
        ("/etc/hostname", "evidence inventory"),
        ("charts/missing-0123456789abcdef.png", "evidence inventory"),
    ],
)
def test_bundle_refuses_links_outside_or_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str, message: str
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    _relink(report, target)
    with pytest.raises(bundle_tool.BundleError, match=message):
        _bundle(tmp_path, str(report), tmp_path / "share.tgz")
    assert not (tmp_path / "share.tgz").exists()


def test_bundle_refuses_symlinked_or_tampered_companions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    first = bundle_tool.local_links(report.read_text(encoding="utf-8"))[0]
    chart = report.parent / first
    original = chart.read_bytes()
    outside = tmp_path / "outside.png"
    outside.write_bytes(original)
    os.chmod(chart, 0o644)
    chart.unlink()
    chart.symlink_to(outside)
    with pytest.raises(bundle_tool.BundleError, match="symlink|outside"):
        _bundle(tmp_path, str(report), tmp_path / "a.tgz")
    chart.unlink()
    chart.write_bytes(b"tampered")
    with pytest.raises(bundle_tool.BundleError, match="inventory digest"):
        _bundle(tmp_path, str(report), tmp_path / "b.tgz")
    # A symlinked chart folder is refused too.
    chart.unlink()
    charts = report.parent / "charts"
    shutil.move(charts, tmp_path / "charts-elsewhere")
    charts.symlink_to(tmp_path / "charts-elsewhere")
    with pytest.raises(bundle_tool.BundleError):
        _bundle(tmp_path, str(report), tmp_path / "c.tgz")
    assert not any((tmp_path / name).exists() for name in ("a.tgz", "b.tgz", "c.tgz"))


def test_bundle_refuses_a_report_outside_the_reports_folder(tmp_path: Path) -> None:
    stray = tmp_path / "notes.md"
    stray.write_text("[x](notes.md)\n", encoding="utf-8")
    with pytest.raises(bundle_tool.BundleError, match="not inside the reports folder"):
        _bundle(tmp_path, str(stray), tmp_path / "x.tgz")
    assert (
        bundle_tool.main(
            [
                "--report",
                str(stray),
                "--out",
                str(tmp_path / "x.tgz"),
                "--root",
                str(tmp_path),
                "--expected-report-sha256",
                "0" * 64,
            ]
        )
        == 1
    )


def test_bundle_parses_and_packs_the_same_report_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    original = report.read_bytes()
    stale = report.parent / "charts" / "suite_scores-0000000000000000.png"
    stale.write_bytes(b"earlier private aggregate chart")
    os.chmod(report, 0o644)
    real_read_bytes, real_read_text = Path.read_bytes, Path.read_text
    touched: list[str] = []

    def edit_after_first_read(path: Path) -> None:
        # Another generation rewrites the report while the bundle tool is reading it.
        if path == report and not touched:
            touched.append("edited")
            report.write_bytes(
                original + b"\n- [stale](charts/suite_scores-0000000000000000.png)\n"
            )

    def read_bytes(self: Path) -> bytes:
        data = real_read_bytes(self)
        edit_after_first_read(self)
        return data

    def read_text(self: Path, *args: Any, **kwargs: Any) -> str:
        text = real_read_text(self, *args, **kwargs)
        edit_after_first_read(self)
        return text

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    monkeypatch.setattr(Path, "read_text", read_text)
    out = _bundle(tmp_path, str(report), tmp_path / "share.tgz")
    monkeypatch.undo()
    assert touched == ["edited"]
    members = _members(out)
    prefix = "_ci_smoke-run1-summary/"
    bundled = members[prefix + "summary.md"]
    # The bundled Markdown is the version that was parsed, and every link it holds is packed.
    assert bundled == original
    links = bundle_tool.local_links(bundled.decode("utf-8"))
    assert all(prefix + link in members for link in links)
    assert prefix + "charts/suite_scores-0000000000000000.png" not in members


def test_every_template_fact_section_names_its_report_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    for template in ("leaderboard", "hypotheses", "limitations", "blog"):
        reports.generate_report(ctx, "_ci_smoke", template=template, run_id="run1")
    fact = (report.parent / "fact_check.md").read_text(encoding="utf-8")
    for template in ("summary", "leaderboard", "hypotheses", "limitations", "blog"):
        section = fact.split(f"## {template}\n\n", 1)[1]
        digest = hashlib.sha256((report.parent / f"{template}.md").read_bytes()).hexdigest()
        assert section.startswith(f"Report file: `{template}.md` sha256 `{digest}`\n")
        out = _bundle(
            tmp_path, f"report/_ci_smoke/run1/{template}.md", tmp_path / f"{template}.tgz"
        )
        assert out.is_file()


def _limitations_with_rounded_fact(root: Path, value: float) -> tuple[bytes, str]:
    """Generate limitations whose only checked caveat fact is shown rounded to 2 places."""
    summary_path = root / "results/_ci_smoke/analysis/summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["audit_value"] = value
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    caveats = root / "studies/_ci_smoke" / reports.STUDY_CAVEATS_FILENAME
    caveats.write_text(
        f"---\ninputs_fingerprint: {summary['inputs_fingerprint']}\n---\n"
        "- Checked value {{fact:/audit_value|.2f}}.\n",
        encoding="utf-8",
    )
    ctx = ServiceContext(root_dir=root)
    reports.generate_report(ctx, "_ci_smoke", template="limitations", run_id="run1")
    folder = root / "report/_ci_smoke/run1"
    return (folder / "limitations.md").read_bytes(), (folder / "fact_check.md").read_text(
        encoding="utf-8"
    )


def test_same_rendered_text_from_other_checked_facts_is_another_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _summary_report(tmp_path)
    first_report, first_fact = _limitations_with_rounded_fact(tmp_path, 1.001)
    # The same checked evidence again: byte-identical report, same marker.
    again_report, again_fact = _limitations_with_rounded_fact(tmp_path, 1.001)
    assert again_report == first_report and again_fact == first_fact
    second_report, second_fact = _limitations_with_rounded_fact(tmp_path, 1.002)
    marker = reports.GENERATION_MARKER
    # Both show "Checked value 1.00": only the generation marker tells them apart.
    assert b"Checked value 1.00." in first_report and b"Checked value 1.00." in second_report
    assert marker.sub("", first_report.decode()) == marker.sub("", second_report.decode())
    assert first_report != second_report and first_fact != second_fact
    # The old sidecar left beside the new report (an interrupted or concurrent writer):
    # its report digest names the first generation's bytes, so it is refused.
    report = tmp_path / "report/_ci_smoke/run1/limitations.md"
    (report.parent / "fact_check.md").write_text(first_fact, encoding="utf-8")
    with pytest.raises(bundle_tool.BundleError, match="different generation"):
        _bundle(tmp_path, str(report), tmp_path / "stale.tgz")
    assert not (tmp_path / "stale.tgz").exists()
    (report.parent / "fact_check.md").write_text(second_fact, encoding="utf-8")
    assert _bundle(tmp_path, str(report), tmp_path / "share.tgz").is_file()


def test_report_without_a_generation_marker_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    # An older Crucible's report: same text, no marker, fact check rebound to its bytes.
    _regenerate(report, reports.GENERATION_MARKER.sub("", report.read_text(encoding="utf-8")))
    with pytest.raises(bundle_tool.BundleError, match="no generation marker"):
        _bundle(tmp_path, str(report), tmp_path / "old.tgz")
    assert not (tmp_path / "old.tgz").exists()


TEMPLATES = ("summary", "leaderboard", "hypotheses", "limitations", "blog")


def _manifest_of(archive_path: Path) -> dict[str, Any]:
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive.getmembers():
            if member.name.endswith("MANIFEST.json"):
                handle = archive.extractfile(member)
                assert handle is not None
                manifest: dict[str, Any] = json.loads(handle.read())
                return manifest
    raise AssertionError("no MANIFEST.json")


@pytest.mark.parametrize("scope", ["run", "pooled"])
def test_every_template_binds_its_analysis_provenance_into_the_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scope: str
) -> None:
    monkeypatch.chdir(tmp_path)
    _summary_report(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    run_id = "run1" if scope == "run" else None
    summary = get_analysis(ctx, "_ci_smoke", run_id=run_id)
    folder = tmp_path / "report/_ci_smoke" / ("run1" if run_id else "latest")
    for template in TEMPLATES:
        reports.generate_report(ctx, "_ci_smoke", template=template, run_id=run_id)
    fact = (folder / "fact_check.md").read_text(encoding="utf-8")
    fingerprint = summary["inputs_fingerprint"]
    for template in TEMPLATES:
        section = fact.split(f"## {template}\n\n", 1)[1].split("\n## ", 1)[0]
        # Each section checks the fingerprint exactly once, and the run id once when the
        # summary has one; never a textual None.
        assert (
            len(re.findall(rf"\| `/inputs_fingerprint` \| {fingerprint} \| match \|", section)) == 1
        )
        run_rows = re.findall(r"^\| [^|]* \| `/run_id` \| ([^|]*) \| (\w+) \|$", section, re.M)
        if summary["run_id"] is None:
            assert run_rows == [], template
        else:
            assert run_rows == [(summary["run_id"], "match")], template
        report = folder / f"{template}.md"
        manifest = _manifest_of(
            _bundle(tmp_path, str(report), tmp_path / f"{scope}-{template}.tgz")
        )
        assert manifest["inputs_fingerprint"] == fingerprint, template
        assert manifest["run_id"] == summary["run_id"], template
        # The same capture path: the review copy carries the same manifest provenance.
        review = tmp_path / f"review-{scope}-{template}"
        _, report_sha, manifest_sha = bundle_tool.capture_review(tmp_path, str(report), review)
        archive = bundle_tool.create_bundle_from_review(
            review,
            tmp_path / f"review-{scope}-{template}.tgz",
            expected_report_sha256=report_sha,
            expected_manifest_sha256=manifest_sha,
        )
        reviewed = _manifest_of(archive)
        assert (reviewed["inputs_fingerprint"], reviewed["run_id"]) == (
            fingerprint,
            summary["run_id"],
        ), template


def test_same_evidence_regenerates_identically_and_a_stale_section_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    first = report.read_bytes()
    first_fact = (report.parent / "fact_check.md").read_text(encoding="utf-8")
    reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert report.read_bytes() == first
    assert (report.parent / "fact_check.md").read_text(encoding="utf-8") == first_fact
    # Another analysis snapshot (only its fingerprint differs; the summary template does
    # not display it): the provenance row changes the marker, so the old section is stale.
    summary_path = tmp_path / "results/_ci_smoke/analysis/summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["inputs_fingerprint"] = "e" * 64
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert report.read_bytes() != first
    (report.parent / "fact_check.md").write_text(first_fact, encoding="utf-8")
    with pytest.raises(bundle_tool.BundleError, match="different generation"):
        _bundle(tmp_path, str(report), tmp_path / "stale.tgz")
    assert not (tmp_path / "stale.tgz").exists()


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        ("drop", "exactly one checked inputs fingerprint"),
        ("conflict", "exactly one checked inputs fingerprint"),
        ("run", "more than one run id"),
    ],
)
def test_sections_without_one_checked_fingerprint_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, edit: str, message: str
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    fact_path = report.parent / "fact_check.md"
    fact = fact_path.read_text(encoding="utf-8")
    row = re.search(
        r"^\| [^|]* \| `/inputs_fingerprint` \| ([0-9a-f]{64}) \| match \|\n", fact, re.M
    )
    run_row = re.search(r"^\| [^|]* \| `/run_id` \| run1 \| match \|\n", fact, re.M)
    assert row is not None and run_row is not None
    if edit == "drop":
        fact = fact.replace(row.group(0), "", 1)
    elif edit == "conflict":
        fact = fact.replace(
            row.group(0), row.group(0) + row.group(0).replace(row.group(1), "f" * 64), 1
        )
    else:
        fact = fact.replace(
            run_row.group(0), run_row.group(0) + run_row.group(0).replace("run1", "run2"), 1
        )
    fact_path.write_text(fact, encoding="utf-8")
    with pytest.raises(bundle_tool.BundleError, match=message):
        _bundle(tmp_path, str(report), tmp_path / "bad.tgz")
    assert not (tmp_path / "bad.tgz").exists()


@pytest.mark.parametrize(
    "template", ["summary", "blog", "leaderboard", "limitations", "hypotheses"]
)
@pytest.mark.parametrize("pooled", [False, True])
def test_summary_without_a_fingerprint_is_refused_with_a_rerun_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, template: str, pooled: bool
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    before = report.read_bytes()
    summary_path = tmp_path / "results/_ci_smoke/analysis/summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary.pop("inputs_fingerprint")
    if pooled:
        summary["run_id"] = None
        summary["requested_scope"] = {"kind": "pooled"}
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    ctx = ServiceContext(root_dir=tmp_path)
    files_before = {
        str(path): path.read_bytes() for path in (tmp_path / "report").rglob("*") if path.is_file()
    }
    with pytest.raises(ServiceError, match="records no inputs fingerprint") as excinfo:
        reports.generate_report(
            ctx, "_ci_smoke", template=template, run_id=None if pooled else "run1"
        )
    assert excinfo.value.status_code == 409
    scope = "" if pooled else " --run-id run1"
    assert f"crucible analyze --study _ci_smoke{scope} --force" in str(excinfo.value)
    assert report.read_bytes() == before
    assert files_before == {
        str(path): path.read_bytes() for path in (tmp_path / "report").rglob("*") if path.is_file()
    }


def test_interrupted_regeneration_leaves_no_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    # A new generation wrote its Markdown, then stopped before writing its fact section:
    # the section left beside it describes the previous (for example pooled) report.
    _regenerate(
        report, report.read_text(encoding="utf-8") + "\nNew public-only text.\n", rebind=False
    )
    with pytest.raises(bundle_tool.BundleError, match="different generation"):
        _bundle(tmp_path, str(report), tmp_path / "share.tgz")
    assert not (tmp_path / "share.tgz").exists()


def test_fact_section_without_a_report_digest_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    fact = report.parent / "fact_check.md"
    # A section written by an older Crucible (no digest line).
    fact.write_text(re.sub(r"Report file: [^\n]*\n", "", fact.read_text(encoding="utf-8")), "utf-8")
    with pytest.raises(bundle_tool.BundleError, match="records no report digest"):
        _bundle(tmp_path, str(report), tmp_path / "share.tgz")
    assert not (tmp_path / "share.tgz").exists()


@pytest.mark.parametrize("replaced", ["fact_check", "report"])
def test_concurrent_replacement_between_reads_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, replaced: str
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    fact = report.parent / "fact_check.md"
    original_fact = fact.read_bytes()
    original_report = report.read_bytes()
    # Prepare another complete generation (new report bytes and their matching section).
    _regenerate(report, report.read_text(encoding="utf-8") + "\nOther generation.\n")
    other_report, other_fact = report.read_bytes(), fact.read_bytes()
    report.write_bytes(original_report)
    fact.write_bytes(original_fact)
    real_read_bytes = Path.read_bytes

    def read_bytes(self: Path) -> bytes:
        data = real_read_bytes(self)
        if self == report and replaced == "fact_check":
            # Between the bundler's report read and its fact-check read, the other
            # generation's section lands.
            fact.write_bytes(other_fact)
        return data

    if replaced == "report":
        # The other generation's report landed, its section not yet.
        report.write_bytes(other_report)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    with pytest.raises(bundle_tool.BundleError, match="different generation"):
        _bundle(tmp_path, str(report), tmp_path / "share.tgz")
    monkeypatch.undo()
    assert not (tmp_path / "share.tgz").exists()


def test_changes_after_both_reads_do_not_affect_the_verified_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    fact = report.parent / "fact_check.md"
    original_report, original_fact = report.read_bytes(), fact.read_bytes()
    real_read_bytes = Path.read_bytes

    def read_bytes(self: Path) -> bytes:
        data = real_read_bytes(self)
        if self == fact:
            # After both reads, a new generation replaces both files.
            os.chmod(report, 0o644)
            report.write_bytes(original_report + b"\nlater\n")
            fact.write_bytes(b"# Fact Check\n\n## summary\n\nreplaced\n")
        return data

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    out = _bundle(tmp_path, str(report), tmp_path / "share.tgz")
    monkeypatch.undo()
    members = _members(out)
    prefix = "_ci_smoke-run1-summary/"
    assert members[prefix + "summary.md"] == original_report
    section = original_fact.decode().split("## summary\n\n", 1)[1].strip()
    assert members[prefix + "FACT_CHECK.md"].decode().endswith(section + "\n")


def test_reference_links_are_resolved_and_code_examples_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    folder = report.parent
    listed = bundle_tool.local_links(report.read_text(encoding="utf-8"))[0]
    code_only = (
        "\n![Again][c]\n\n[c]: <" + listed + '> "Listed chart"\n\n'
        "```markdown\n[example](missing.md)\n```\n\n"
        "Inline code `[x](absent.md)` is not a link.\n\n"
        "    [indented](gone.md)\n"
    )
    _regenerate(report, report.read_text(encoding="utf-8") + code_only)
    links = bundle_tool.local_links(report.read_text(encoding="utf-8"))
    assert not {"missing.md", "absent.md", "gone.md"} & set(links)
    # A reference-style link to an inventory file is fine; code examples are not links.
    members = _members(_bundle(tmp_path, str(report), tmp_path / "s.tgz"))
    assert f"_ci_smoke-run1-summary/{listed}" in members
    # A reference-style link to an unlisted file is seen, and refused.
    (folder / "notes.md").write_text("notes\n", encoding="utf-8")
    _regenerate(
        report, report.read_text(encoding="utf-8") + '\nSee [notes][n].\n\n[n]: <notes.md> "N"\n'
    )
    with pytest.raises(bundle_tool.BundleError, match="'notes.md', which is not in"):
        _bundle(tmp_path, str(report), tmp_path / "t.tgz")
    assert not (tmp_path / "t.tgz").exists()


def _caveats(root: Path, body: str, fingerprint: str | None) -> None:
    header = f"---\ninputs_fingerprint: {fingerprint}\n---\n" if fingerprint else ""
    (root / "studies/_ci_smoke/limitations.md").write_text(header + body, encoding="utf-8")


@pytest.mark.parametrize(
    "target",
    [
        "charts/suite_scores-0000000000000000.png",  # retained chart of an earlier generation
        "fact_check.md",  # the shared sidecar with every template's section
        "FACT_CHECK.md",
        "MANIFEST.json",
        "summary.md",  # the report itself
        "leaderboard.md",  # another report in the folder
    ],
)
def test_bound_caveat_links_to_unlisted_files_leave_no_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    monkeypatch.chdir(tmp_path)
    report, summary = _summary_report(tmp_path)
    folder = report.parent
    (folder / "charts" / "suite_scores-0000000000000000.png").write_bytes(b"earlier private")
    (folder / "leaderboard.md").write_text("# other\n", encoding="utf-8")
    (folder / "FACT_CHECK.md").write_text("decoy\n", encoding="utf-8")
    (folder / "MANIFEST.json").write_text("{}\n", encoding="utf-8")
    # Supported, fingerprint-bound caveats carrying an ordinary Markdown link.
    fingerprint = summary["inputs_fingerprint"]
    assert fingerprint is None or isinstance(fingerprint, str)
    _caveats(tmp_path, f"- See [the evidence]({target}).\n", fingerprint)
    ctx = ServiceContext(root_dir=tmp_path)
    output = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert f"]({target})" in output["content"]
    with pytest.raises(bundle_tool.BundleError, match="not in this generation's evidence"):
        _bundle(tmp_path, str(report), tmp_path / "share.tgz")
    assert not (tmp_path / "share.tgz").exists()


def test_the_inventory_lists_exactly_the_current_charts_with_full_digests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    folder = report.parent
    (folder / "charts" / "suite_scores-0000000000000000.png").write_bytes(b"retained")
    section = (folder / "fact_check.md").read_text(encoding="utf-8").split("## summary\n\n")[1]
    linked = bundle_tool.local_links(report.read_text(encoding="utf-8"))
    rows = re.findall(r"^- `([^`]+)` sha256 `([0-9a-f]{64})`$", section, re.M)
    assert f"Evidence files: {len(linked)}\n" in section
    assert sorted(path for path, _ in rows) == sorted(linked)
    for path, digest in rows:
        assert hashlib.sha256((folder / path).read_bytes()).hexdigest() == digest
    members = _members(_bundle(tmp_path, str(report), tmp_path / "ok.tgz"))
    prefix = "_ci_smoke-run1-summary/"
    expected = ["summary.md", "FACT_CHECK.md", "MANIFEST.json", *linked]
    assert set(members) == {prefix + name for name in expected}
    # Templates without charts list an empty inventory and still bundle.
    ctx = ServiceContext(root_dir=tmp_path)
    reports.generate_report(ctx, "_ci_smoke", template="leaderboard", run_id="run1")
    fact = (folder / "fact_check.md").read_text(encoding="utf-8")
    assert "Evidence files: 0\n" in fact.split("## leaderboard\n\n", 1)[1]
    leader = _members(_bundle(tmp_path, str(folder / "leaderboard.md"), tmp_path / "l.tgz"))
    assert set(leader) == {
        f"_ci_smoke-run1-leaderboard/{name}"
        for name in ("leaderboard.md", "FACT_CHECK.md", "MANIFEST.json")
    }


def _tamper_inventory(report: Path, rows: list[str], count: int | None = None) -> None:
    """Replace the summary section's inventory, keeping its valid report digest line."""
    fact = report.parent / "fact_check.md"
    head, rest = fact.read_text(encoding="utf-8").split("## summary\n\n", 1)
    digest_line, rest = rest.split("\n", 1)
    table = rest[rest.index("| Claim") :]
    listed = count if count is not None else len(rows)
    inventory = f"Evidence files: {listed}\n" + "".join(f"{row}\n" for row in rows)
    fact.write_text(f"{head}## summary\n\n{digest_line}\n{inventory}\n{table}", encoding="utf-8")


_A = hashlib.sha256(b"a").hexdigest()


@pytest.mark.parametrize(
    ("rows", "count", "message"),
    [
        # Listed twice, exactly or differing only in case (one file on case-insensitive disks).
        (["charts/a-{h}.png {d}", "charts/a-{h}.png {d}"], None, "listed twice"),
        (["charts/a-{h}.png {d}", "charts/A-{h}.png {d}"], None, "listed twice"),
        (["../outside.png {d}"], None, "plain relative path"),
        (["/etc/hostname {d}"], None, "plain relative path"),
        (["./charts/a-{h}.png {d}"], None, "plain relative path"),
        (["MANIFEST.json {d}"], None, "metadata name"),
        (["charts/fact_check.md {d}"], None, "metadata name"),
        (["Summary.md {d}"], None, "metadata name"),
        # Only generated, content-addressed charts: no generic evidence files.
        (["evidence.json {d}"], None, "not a generated chart"),
        (["charts/a.png {d}"], None, "not a generated chart"),
        (["charts/a-{h}.svg {d}"], None, "not a generated chart"),
        (["charts/sub/a-{h}.png {d}"], None, "not a generated chart"),
        (["notes/a-{h}.png {d}"], None, "not a generated chart"),
        (["charts/a-0000000000000000.png {d}"], None, "does not match its listed digest"),
        (["charts/a-{h}.png {d}"], 2, "malformed"),
        (["charts/a-{h}.png {d}", "charts/b-{h}.png {d}"], 1, "more files"),
        (["charts/missing-{h}.png {d}"], None, "does not exist"),
        (["charts/link-{h}.png {d}"], None, "symlink"),
        (["charts/z-0000000000000000.png " + "0" * 64], None, "inventory digest"),
    ],
)
def test_invalid_inventories_are_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    rows: list[str],
    count: int | None,
    message: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    charts = report.parent / "charts"
    for name in ("a", "b", "z"):
        suffix = "0000000000000000" if name == "z" else _A[:16]
        (charts / f"{name}-{suffix}.png").write_bytes(b"a")
    (charts / f"link-{_A[:16]}.png").symlink_to(charts / f"a-{_A[:16]}.png")
    entries = [row.replace("{h}", _A[:16]).replace("{d}", _A).split(" ") for row in rows]
    # The report links exactly the listed paths, so only the listed entries decide.
    links = "".join(f"![e]({path})\n" for path in dict.fromkeys(p for p, _ in entries))
    _regenerate(report, "# Summary\n\n" + links)
    _tamper_inventory(report, [f"- `{path}` sha256 `{digest}`" for path, digest in entries], count)
    with pytest.raises(bundle_tool.BundleError, match=message):
        _bundle(tmp_path, str(report), tmp_path / "x.tgz")
    assert not (tmp_path / "x.tgz").exists()


def test_an_unlinked_retained_chart_added_to_a_valid_section_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    folder = report.parent
    # A retained chart from an earlier (for example private-seed) generation.
    old = b"earlier private aggregate chart"
    old_digest = hashlib.sha256(old).hexdigest()
    old_path = f"charts/suite_scores-{old_digest[:16]}.png"
    (folder / old_path).write_bytes(old)
    report_before = report.read_bytes()
    fact = folder / "fact_check.md"
    text = fact.read_text(encoding="utf-8")
    head, rest = text.split("## summary\n\n", 1)
    count = re.match(r"Report file: [^\n]*\nEvidence files: ([0-9]+)\n", rest)
    assert count is not None
    # Same valid report digest; one more inventory row the report never links.
    altered = rest.replace(
        f"Evidence files: {count.group(1)}\n",
        f"Evidence files: {int(count.group(1)) + 1}\n- `{old_path}` sha256 `{old_digest}`\n",
        1,
    )
    fact.write_text(head + "## summary\n\n" + altered, encoding="utf-8")
    assert report.read_bytes() == report_before
    with pytest.raises(bundle_tool.BundleError, match="does not link"):
        _bundle(tmp_path, str(report), tmp_path / "x.tgz")
    assert not (tmp_path / "x.tgz").exists()


def test_fact_section_without_an_inventory_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    fact = report.parent / "fact_check.md"
    text = fact.read_text(encoding="utf-8")
    fact.write_text(re.sub(r"Evidence files: [0-9]+\n(- [^\n]*\n)*", "", text), encoding="utf-8")
    with pytest.raises(bundle_tool.BundleError, match="no evidence inventory"):
        _bundle(tmp_path, str(report), tmp_path / "x.tgz")
    assert not (tmp_path / "x.tgz").exists()


def test_archives_are_byte_identical_across_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time

    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    first = _bundle(tmp_path, str(report), tmp_path / "a.tgz").read_bytes()
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 3600)
    second = _bundle(tmp_path, str(report), tmp_path / "b.tgz").read_bytes()
    assert first == second
    assert first[4:8] == b"\x00\x00\x00\x00"  # gzip header mtime


def test_a_replaced_report_is_refused_even_when_internally_consistent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    reviewed = hashlib.sha256(report.read_bytes()).hexdigest()
    # After review, another writer completes a valid new generation at the same path
    # (report, charts and its own bound fact-check section all consistent).
    ctx = ServiceContext(root_dir=tmp_path)
    raw = tmp_path / "results/_ci_smoke/raw/run1/results.jsonl"
    raw.write_text(raw.read_text(encoding="utf-8").replace('"score":0.5', '"score":0.25'), "utf-8")
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert hashlib.sha256(report.read_bytes()).hexdigest() != reviewed
    with pytest.raises(bundle_tool.BundleError, match="not the reviewed report"):
        _bundle(tmp_path, str(report), tmp_path / "x.tgz", expected=reviewed)
    assert not (tmp_path / "x.tgz").exists()
    # The successor itself bundles once it is reviewed (its own digest passed).
    assert _bundle(tmp_path, str(report), tmp_path / "y.tgz").is_file()
    # A missing or malformed digest is refused by the CLI and the function.
    with pytest.raises(bundle_tool.BundleError, match="64-character"):
        _bundle(tmp_path, str(report), tmp_path / "z.tgz", expected="abc")
    with pytest.raises(SystemExit):
        bundle_tool.main(["--report", str(report), "--out", str(tmp_path / "w.tgz")])


@pytest.mark.parametrize(
    "html",
    [
        '<img src="notes.png">',
        "<a href='notes.md'>notes</a>",
        '<div>\n<img srcset="charts/old-0000000000000000.png 2x">\n</div>',
        '<a href="fact_check.md">all sections</a>',
    ],
)
def test_local_raw_html_references_are_checked_like_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, html: str
) -> None:
    monkeypatch.chdir(tmp_path)
    report, summary = _summary_report(tmp_path)
    (report.parent / "notes.png").write_bytes(b"n")
    (report.parent / "notes.md").write_text("n\n", encoding="utf-8")
    fingerprint = summary["inputs_fingerprint"]
    assert fingerprint is None or isinstance(fingerprint, str)
    # Study caveats pass raw HTML through unescaped.
    _caveats(tmp_path, f"- Evidence: {html}\n\n{html}\n", fingerprint)
    ctx = ServiceContext(root_dir=tmp_path)
    content = reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")[
        "content"
    ]
    assert html.split("\n")[0] in content
    with pytest.raises(bundle_tool.BundleError, match="not in this generation's evidence"):
        _bundle(tmp_path, str(report), tmp_path / "x.tgz")
    assert not (tmp_path / "x.tgz").exists()


def test_external_html_and_html_code_examples_stay_valid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    extra = (
        '\n<a href="https://example.com/notes.md">external</a> <a href="#top">anchor</a>\n\n'
        '`<img src="inline.png">`\n\n```html\n<img src="fenced.png">\n```\n'
    )
    _regenerate(report, report.read_text(encoding="utf-8") + extra)
    assert not {"inline.png", "fenced.png", "https://example.com/notes.md"} & set(
        bundle_tool.local_links(report.read_text(encoding="utf-8"))
    )
    assert _bundle(tmp_path, str(report), tmp_path / "ok.tgz").is_file()


@pytest.mark.parametrize(
    "html,expected",
    [
        ('<img src="charts%2Fstale.png">', ["charts/stale.png"]),
        ('<a href="./other.md#part">o</a>', ["./other.md"]),
        ('<a href="other%20x.md?y=1">o</a>', ["other x.md"]),
        ('<IMG SRC="UP.png">', ["UP.png"]),
        ("<img src = charts/bare.png>", ["charts/bare.png"]),
        ('<img srcset="a.png 1x, charts/b.png 2x">', ["a.png", "charts/b.png"]),
        ('<a href="/abs.md">a</a>', ["/abs.md"]),
        ('<a href="#x" ping="fact_check.md other.md">p</a>', ["fact_check.md", "other.md"]),
        ('<q cite="notes.md">q</q> <img src="#" longdesc="desc.md">', ["notes.md", "desc.md"]),
        ('<svg><image xlink:href="charts/old.png"/></svg>', ["charts/old.png"]),
        ('<img src="a.png" usemap="#m"> <img usemap="maps.html#m">', ["a.png", "maps.html"]),
        ('<img src="//cdn.example.com/a.png"> <a href="mailto:x@y">m</a>', []),
        ('<!-- <img src="commented.png"> -->', []),
        ('    <img src="indented-code.png">', []),
        ('```\n<img src="fenced.png">\n```', []),
    ],
)
def test_raw_html_reference_discovery(html: str, expected: list[str]) -> None:
    assert bundle_tool.local_links(html) == expected


def test_capture_review_pins_the_reviewed_generation_against_a_later_successor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import stat as stat_module

    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    reviewed_bytes = report.read_bytes()
    review = tmp_path / "review/summary"
    folder, digest, manifest_digest = bundle_tool.capture_review(tmp_path, str(report), review)
    assert digest == hashlib.sha256(reviewed_bytes).hexdigest()
    assert manifest_digest == hashlib.sha256((folder / "MANIFEST.json").read_bytes()).hexdigest()
    # The review folder holds exactly the archive contents, read-only.
    direct = _members(_bundle(tmp_path, str(report), tmp_path / "direct.tgz"))
    prefix = "_ci_smoke-run1-summary/"
    captured = {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }
    assert {prefix + name for name in captured} == set(direct)
    # Read-only: owner-readable and no write bit (0444, or 0400 under a restrictive umask).
    modes = [stat_module.S_IMODE((folder / name).stat().st_mode) for name in captured]
    assert all(mode & stat_module.S_IRUSR and not mode & 0o222 for mode in modes)
    # Never overwritten.
    with pytest.raises(bundle_tool.BundleError, match="already exists"):
        bundle_tool.capture_review(tmp_path, str(report), review)

    # A different, internally consistent generation now completes at the same path.
    ctx = ServiceContext(root_dir=tmp_path)
    raw = tmp_path / "results/_ci_smoke/raw/run1/results.jsonl"
    raw.write_text(raw.read_text(encoding="utf-8").replace('"score":0.5', '"score":0.25'), "utf-8")
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert report.read_bytes() != reviewed_bytes
    out = bundle_tool.create_bundle_from_review(
        folder,
        tmp_path / "pinned.tgz",
        expected_report_sha256=digest,
        expected_manifest_sha256=manifest_digest,
    )
    pinned = _members(out)
    assert pinned[prefix + "summary.md"] == reviewed_bytes
    # Byte-identical to the bundle of the reviewed generation taken before the successor.
    assert pinned == direct
    assert out.read_bytes() == (tmp_path / "direct.tgz").read_bytes()

    # The CLI does the same with both digests, and refuses a wrong one of either.
    def cli(report_digest: str, manifest: str | None, out_name: str) -> int:
        argv = ["--review", str(folder), "--expected-report-sha256", report_digest]
        if manifest is not None:
            argv += ["--expected-manifest-sha256", manifest]
        return int(bundle_tool.main([*argv, "--out", str(tmp_path / out_name)]))

    assert cli(digest, manifest_digest, "cli.tgz") == 0
    assert cli("0" * 64, manifest_digest, "bad1.tgz") == 1
    assert cli(digest, "0" * 64, "bad2.tgz") == 1
    assert cli(digest, "not-a-digest", "bad3.tgz") == 1
    # No insecure fallback: --review without the manifest digest is a usage error.
    with pytest.raises(SystemExit):
        cli(digest, None, "bad4.tgz")
    # The manifest digest belongs to --review only.
    with pytest.raises(SystemExit):
        bundle_tool.main(
            [
                "--report",
                str(report),
                "--expected-report-sha256",
                digest,
                "--expected-manifest-sha256",
                manifest_digest,
                "--out",
                str(tmp_path / "bad5.tgz"),
            ]
        )
    assert not any((tmp_path / f"bad{i}.tgz").exists() for i in range(1, 6))
    with pytest.raises(bundle_tool.BundleError, match="--expected-manifest-sha256 must be"):
        bundle_tool.create_bundle_from_review(
            folder,
            tmp_path / "x.tgz",
            expected_report_sha256=digest,
            expected_manifest_sha256="abc",
        )


def _writable(path: Path) -> None:
    path.chmod(0o644)


def _recompute_manifest(folder: Path) -> str:
    """Rewrite MANIFEST.json exactly as the bundler would for the folder's current files;
    return its new SHA-256 (a self-consistent forgery)."""
    old = json.loads((folder / "MANIFEST.json").read_text(encoding="utf-8"))
    files = {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file() and path.name != "MANIFEST.json"
    }
    data = bundle_tool._manifest(tuple(old["report"].split("/")), old["template"], files)
    _writable(folder / "MANIFEST.json")
    (folder / "MANIFEST.json").write_bytes(data)
    return hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize(
    "tamper,message",
    [
        ("edit_report", "does not match its manifest digest"),
        ("edit_chart", "does not match its manifest digest"),
        ("edit_fact_check", "does not match its manifest digest"),
        ("fact_check_recomputed_manifest", "MANIFEST.json is not the captured one"),
        ("extra_file", "does not match its manifest"),
        ("remove_chart", "does not match its manifest"),
        ("symlink_chart", "symlink"),
        ("rewrite_manifest", "MANIFEST.json is not the captured one"),
        ("remove_manifest", "has no MANIFEST.json"),
        ("wrong_digest", "not the reviewed report"),
        ("wrong_manifest_digest", "MANIFEST.json is not the captured one"),
    ],
)
def test_tampered_review_folders_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tamper: str, message: str
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    folder, digest, manifest_digest = bundle_tool.capture_review(
        tmp_path, str(report), tmp_path / "rv"
    )
    chart = next((folder / "charts").iterdir())
    fact = folder / "FACT_CHECK.md"
    if tamper == "edit_report":
        _writable(folder / "summary.md")
        (folder / "summary.md").write_bytes(b"# other\n")
    elif tamper == "edit_chart":
        _writable(chart)
        chart.write_bytes(b"x")
    elif tamper in {"edit_fact_check", "fact_check_recomputed_manifest"}:
        # Change the provenance the manifest is derived from (the run id row).
        text = fact.read_text(encoding="utf-8")
        edited = re.sub(r"(\| `/run_id` \| )[A-Za-z0-9._-]+( \| match \|)", r"\g<1>999999\2", text)
        assert edited != text
        _writable(fact)
        fact.write_text(edited, encoding="utf-8")
        if tamper == "fact_check_recomputed_manifest":
            forged = _recompute_manifest(folder)
            assert forged != manifest_digest
            # The forgery is otherwise self-consistent: only the pinned manifest digest
            # stops it (with its own digest it would be accepted, run id 999999 and all).
            _, files = bundle_tool.collect_review(
                folder, expected_report_sha256=digest, expected_manifest_sha256=forged
            )
            assert json.loads(files["MANIFEST.json"])["run_id"] == "999999"
    elif tamper == "extra_file":
        (folder / "notes.md").write_text("n\n", encoding="utf-8")
    elif tamper == "remove_chart":
        chart.unlink()
    elif tamper == "symlink_chart":
        data = chart.read_bytes()
        chart.unlink()
        (tmp_path / "elsewhere.png").write_bytes(data)
        chart.symlink_to(tmp_path / "elsewhere.png")
    elif tamper == "rewrite_manifest":
        # A self-consistent manifest for a report edited to drop its chart links.
        manifest = json.loads((folder / "MANIFEST.json").read_text(encoding="utf-8"))
        _writable(folder / "summary.md")
        (folder / "summary.md").write_bytes(b"# Summary\n")
        manifest["files"]["summary.md"] = hashlib.sha256(b"# Summary\n").hexdigest()
        _writable(folder / "MANIFEST.json")
        (folder / "MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
        digest = manifest["files"]["summary.md"]
    elif tamper == "remove_manifest":
        (folder / "MANIFEST.json").unlink()
    elif tamper == "wrong_digest":
        digest = "f" * 64
    elif tamper == "wrong_manifest_digest":
        manifest_digest = "e" * 64
    with pytest.raises(bundle_tool.BundleError, match=message):
        bundle_tool.create_bundle_from_review(
            folder,
            tmp_path / "x.tgz",
            expected_report_sha256=digest,
            expected_manifest_sha256=manifest_digest,
        )
    assert not (tmp_path / "x.tgz").exists()


def test_an_interrupted_capture_leaves_no_review_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    real_fsync = os.fsync
    calls = {"n": 0}

    def failing_fsync(fd: int) -> None:
        calls["n"] += 1
        if calls["n"] == 3:  # after two files were written
            raise OSError(28, "No space left on device")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", failing_fsync)
    with pytest.raises(bundle_tool.BundleError, match="nothing was kept, capture again"):
        bundle_tool.capture_review(tmp_path, str(report), tmp_path / "rv")
    monkeypatch.setattr(os, "fsync", real_fsync)
    assert not (tmp_path / "rv").exists()
    # Capturing again into the same folder then works.
    folder, _, _ = bundle_tool.capture_review(tmp_path, str(report), tmp_path / "rv")
    assert (folder / "MANIFEST.json").is_file()


def test_capture_review_refuses_an_inconsistent_generation_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    _regenerate(report, report.read_text(encoding="utf-8") + "\nUnbound text.\n", rebind=False)
    with pytest.raises(bundle_tool.BundleError, match="different generation"):
        bundle_tool.capture_review(tmp_path, str(report), tmp_path / "rv")
    assert not (tmp_path / "rv").exists()
    # CLI argument rules: capture takes no --out/--expected digest.
    with pytest.raises(SystemExit):
        bundle_tool.main(
            ["--report", str(report), "--capture-review", str(tmp_path / "a"), "--out", "x"]
        )


@pytest.mark.parametrize(
    "value,expected",
    [
        ("charts/a.png\t2x", ["charts/a.png"]),
        ("charts/a.png\n2x, b.png 1x", ["charts/a.png", "b.png"]),
        ("charts/a.png\r\n  2x,\n\tb.png\f1x", ["charts/a.png", "b.png"]),
        ("data:image/png;base64,AA,BB 1x, local.png 2x", ["local.png"]),
        ("data:image/svg+xml,<svg/>,", []),
        ("x.png (w,h) 1x, y.png", ["x.png", "y.png"]),
        ("a.png,b.png", ["a.png,b.png"]),  # one URL per the grammar: checked, refused
        ("  ,, z.png 100w ,", ["z.png"]),
    ],
)
def test_srcset_candidates_follow_the_html_grammar(value: str, expected: list[str]) -> None:
    html = f'<img srcset="{value}">'.replace("\n", "&#10;")
    assert bundle_tool.local_links(html) == expected
    assert bundle_tool.local_links(f'<link imagesrcset="{value}">'.replace("\n", "&#10;")) == (
        expected
    )


def test_srcset_with_tab_descriptor_to_an_inventoried_chart_bundles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    chart = next(link for link in bundle_tool.local_links(report.read_text(encoding="utf-8")))
    extra = f'\n<img srcset="{chart}\t2x, data:image/png;base64,AA,BB 1x">\n'
    _regenerate(report, report.read_text(encoding="utf-8") + extra)
    assert _bundle(tmp_path, str(report), tmp_path / "ok.tgz").is_file()


def _bundle_cli(root: Path, *argv: str) -> tuple[int, str]:
    """Run the bundler in a child process with a timeout (a blocking open would hang)."""
    import subprocess

    try:
        child = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts/report_bundle.py"),
                "--root",
                str(root),
                *argv,
            ],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=root,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("the bundler blocked on a special file instead of refusing it")
    return child.returncode, child.stdout + child.stderr


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs FIFOs")
def test_fifos_in_report_or_review_folders_are_refused_without_blocking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import stat as stat_module

    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    folder, digest, manifest_digest = bundle_tool.capture_review(
        tmp_path, str(report), tmp_path / "rv"
    )
    # A captured chart replaced by a FIFO: refused before any read.
    chart = next((folder / "charts").iterdir())
    chart.unlink()
    os.mkfifo(chart)
    code, output = _bundle_cli(
        tmp_path,
        "--review",
        str(folder),
        "--expected-report-sha256",
        digest,
        "--expected-manifest-sha256",
        manifest_digest,
        "--out",
        str(tmp_path / "x.tgz"),
    )
    assert code == 1 and "not a regular file" in output, output
    assert stat_module.S_ISFIFO(os.lstat(chart).st_mode)
    assert not (tmp_path / "x.tgz").exists()
    # The report folder's fact_check.md replaced by a FIFO: capture refuses, writes nothing.
    fact = report.parent / "fact_check.md"
    fact.unlink()
    os.mkfifo(fact)
    code, output = _bundle_cli(
        tmp_path, "--report", str(report), "--capture-review", str(tmp_path / "rv2")
    )
    assert code == 1 and "fact_check.md" in output, output
    assert stat_module.S_ISFIFO(os.lstat(fact).st_mode)
    assert not (tmp_path / "rv2").exists()
