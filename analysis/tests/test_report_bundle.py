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
from crucible.service import ServiceContext, reports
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

    out = bundle_tool.create_bundle(
        tmp_path, "report/_ci_smoke/run1/summary.md", tmp_path / "share.tgz"
    )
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
    # A run-scoped summary states its run id; provenance comes from the report's own facts.
    assert manifest["run_id"] == summary["run_id"] == "run1"
    assert manifest["inputs_fingerprint"] is None
    assert manifest["files"] == {
        name[len(prefix) :]: hashlib.sha256(data).hexdigest()
        for name, data in members.items()
        if not name.endswith("MANIFEST.json")
    }
    # Written once: an existing archive is never replaced.
    with pytest.raises(bundle_tool.BundleError, match="already exists"):
        bundle_tool.create_bundle(tmp_path, "report/_ci_smoke/run1/summary.md", out)


def _regenerate(report: Path, new_text: str, *, rebind: bool = True) -> None:
    """Write ``new_text`` as the report; with ``rebind``, update its fact-check digest too,
    as a complete generation would (without it, the generation was interrupted)."""
    os.chmod(report, 0o644)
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
        ("../../other/run1/summary.md", "does not stay inside"),
        ("/etc/hostname", "does not stay inside"),
        ("charts/missing-0123456789abcdef.png", "does not exist"),
    ],
)
def test_bundle_refuses_links_outside_or_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str, message: str
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    _relink(report, target)
    with pytest.raises(bundle_tool.BundleError, match=message):
        bundle_tool.create_bundle(tmp_path, str(report), tmp_path / "share.tgz")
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
        bundle_tool.create_bundle(tmp_path, str(report), tmp_path / "a.tgz")
    chart.unlink()
    chart.write_bytes(b"tampered")
    with pytest.raises(bundle_tool.BundleError, match="content hash"):
        bundle_tool.create_bundle(tmp_path, str(report), tmp_path / "b.tgz")
    # A symlinked chart folder is refused too.
    chart.unlink()
    charts = report.parent / "charts"
    shutil.move(charts, tmp_path / "charts-elsewhere")
    charts.symlink_to(tmp_path / "charts-elsewhere")
    with pytest.raises(bundle_tool.BundleError):
        bundle_tool.create_bundle(tmp_path, str(report), tmp_path / "c.tgz")
    assert not any((tmp_path / name).exists() for name in ("a.tgz", "b.tgz", "c.tgz"))


def test_bundle_refuses_a_report_outside_the_reports_folder(tmp_path: Path) -> None:
    stray = tmp_path / "notes.md"
    stray.write_text("[x](notes.md)\n", encoding="utf-8")
    with pytest.raises(bundle_tool.BundleError, match="not inside the reports folder"):
        bundle_tool.create_bundle(tmp_path, str(stray), tmp_path / "x.tgz")
    assert (
        bundle_tool.main(
            ["--report", str(stray), "--out", str(tmp_path / "x.tgz"), "--root", str(tmp_path)]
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
    out = bundle_tool.create_bundle(tmp_path, str(report), tmp_path / "share.tgz")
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
        out = bundle_tool.create_bundle(
            tmp_path, f"report/_ci_smoke/run1/{template}.md", tmp_path / f"{template}.tgz"
        )
        assert out.is_file()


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
        bundle_tool.create_bundle(tmp_path, str(report), tmp_path / "share.tgz")
    assert not (tmp_path / "share.tgz").exists()


def test_fact_section_without_a_report_digest_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    fact = report.parent / "fact_check.md"
    # A section written by an older Crucible (no digest line).
    fact.write_text(
        re.sub(r"Report file: [^\n]*\n\n", "", fact.read_text(encoding="utf-8")), "utf-8"
    )
    with pytest.raises(bundle_tool.BundleError, match="records no report digest"):
        bundle_tool.create_bundle(tmp_path, str(report), tmp_path / "share.tgz")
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
        bundle_tool.create_bundle(tmp_path, str(report), tmp_path / "share.tgz")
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
    out = bundle_tool.create_bundle(tmp_path, str(report), tmp_path / "share.tgz")
    monkeypatch.undo()
    members = _members(out)
    prefix = "_ci_smoke-run1-summary/"
    assert members[prefix + "summary.md"] == original_report
    section = original_fact.decode().split("## summary\n\n", 1)[1].strip()
    assert members[prefix + "FACT_CHECK.md"].decode().endswith(section + "\n")


def test_reference_links_are_bundled_and_code_examples_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    folder = report.parent
    (folder / "charts" / "plot.png").write_bytes(b"plot")
    (folder / "notes.md").write_text("notes\n", encoding="utf-8")
    extra = (
        "\n![Evidence][plot]\n\nSee [the notes][n].\n\n"
        '[plot]: charts/plot.png\n[n]: <notes.md> "Notes"\n\n'
        "```markdown\n[example](missing.md)\n```\n\n"
        "Inline code `[x](absent.md)` is not a link.\n\n"
        "    [indented](gone.md)\n"
    )
    _regenerate(report, report.read_text(encoding="utf-8") + extra)
    links = bundle_tool.local_links(report.read_text(encoding="utf-8"))
    assert "charts/plot.png" in links and "notes.md" in links
    assert not {"missing.md", "absent.md", "gone.md"} & set(links)
    members = _members(bundle_tool.create_bundle(tmp_path, str(report), tmp_path / "s.tgz"))
    assert "_ci_smoke-run1-summary/charts/plot.png" in members
    assert "_ci_smoke-run1-summary/notes.md" in members


def test_archives_are_byte_identical_across_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time

    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    first = bundle_tool.create_bundle(tmp_path, str(report), tmp_path / "a.tgz").read_bytes()
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 3600)
    second = bundle_tool.create_bundle(tmp_path, str(report), tmp_path / "b.tgz").read_bytes()
    assert first == second
    assert first[4:8] == b"\x00\x00\x00\x00"  # gzip header mtime
