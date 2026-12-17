"""Tests for scripts/report_bundle.py: share one report with only its own linked files."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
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


def _relink(report: Path, target: str) -> None:
    text = report.read_text(encoding="utf-8")
    first = bundle_tool.local_links(text)[0]
    os.chmod(report, 0o644)
    report.write_text(text.replace(f"]({first})", f"]({target})", 1), encoding="utf-8")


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
