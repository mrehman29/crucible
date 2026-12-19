"""Correctly bound malformed inputs through each real bundle CLI path."""

import hashlib
import json
import os
import subprocess
import sys

import pytest
from crucible.service import report_evidence as evidence

from .test_report_bundle import REPO_ROOT, _forge, _summary_report, bundle_tool


@pytest.mark.parametrize("mode", ["direct", "capture", "review"])
@pytest.mark.parametrize("defect", ["utf8", "fact_status", "caveat_status", "deep"])
def test_bound_refusals_all_cli_paths(tmp_path, monkeypatch, mode, defect):
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    review = tmp_path / "review"
    if mode == "review":
        bundle_tool.capture_review(tmp_path, str(report), review)
    if defect == "utf8":
        (report.parent / "fact_check.md").write_bytes(b"\xff")
    else:

        def edit(payload):
            if defect == "fact_status":
                payload["facts"][0]["status"] = []
            elif defect == "caveat_status":
                payload["caveats"]["status"] = {}
            else:
                deep = 0
                for _ in range(102):
                    deep = [deep]
                payload["facts"][0]["value"] = deep

        if defect == "deep":
            with monkeypatch.context() as patch:
                patch.setattr(
                    evidence,
                    "canonical_bytes",
                    lambda p: json.dumps(
                        p, sort_keys=True, separators=(",", ":"), ensure_ascii=True
                    ).encode(),
                )
                _forge(report, edit=edit)
        else:
            _forge(report, edit=edit)
    digest = hashlib.sha256(report.read_bytes()).hexdigest()
    out = tmp_path / "refused.tgz"
    args = [sys.executable, str(REPO_ROOT / "scripts/report_bundle.py"), "--root", str(tmp_path)]
    if mode == "review":
        sources = ((report.name, report), ("FACT_CHECK.md", report.parent / "fact_check.md"))
        for name, source in sources:
            target = review / name
            os.chmod(target, 0o644)
            target.write_bytes(source.read_bytes())
        manifest_path = review / "MANIFEST.json"
        manifest = json.loads(manifest_path.read_text())
        for name in manifest["files"]:
            manifest["files"][name] = hashlib.sha256((review / name).read_bytes()).hexdigest()
        os.chmod(manifest_path, 0o644)
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        pin = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        args += [
            "--review",
            str(review),
            "--expected-report-sha256",
            digest,
            "--expected-manifest-sha256",
            pin,
            "--out",
            str(out),
        ]
    elif mode == "capture":
        args += ["--report", str(report), "--capture-review", str(tmp_path / "refused-review")]
    else:
        args += ["--report", str(report), "--expected-report-sha256", digest, "--out", str(out)]
    completed = subprocess.run(args, capture_output=True, text=True, timeout=15)
    assert completed.returncode == 1
    assert "error:" in completed.stderr and "Traceback" not in completed.stderr
    expected = {
        "utf8": "UTF-8",
        "deep": "canonical JSON",
        "fact_status": "fact row",
        "caveat_status": "caveat",
    }
    assert expected[defect] in completed.stderr
    assert not out.exists() and not (tmp_path / "refused-review").exists()


def test_archive_temp_permission_error_typed(tmp_path, monkeypatch):
    monkeypatch.setattr(
        bundle_tool.tempfile,
        "mkstemp",
        lambda **kwargs: (_ for _ in ()).throw(PermissionError(13, "Permission denied")),
    )
    with pytest.raises(bundle_tool.BundleError, match="writable folder"):
        bundle_tool._write_archive("control", {"file": b"control"}, tmp_path / "out.tgz")
    assert not list(tmp_path.iterdir())


def test_producer_deep_summary_refusal_keeps_report_tree(tmp_path, monkeypatch):
    from crucible.service import ServiceContext, ServiceError, reports

    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    prior = {
        p.relative_to(report.parent): p.read_bytes()
        for p in report.parent.rglob("*")
        if p.is_file()
    }
    path = tmp_path / "results/_ci_smoke/analysis/summary.json"
    summary = json.loads(path.read_text())
    deep = 0
    for _ in range(102):
        deep = [deep]
    summary["nested"] = deep
    path.write_text(json.dumps(summary))
    with pytest.raises(ServiceError) as refusal:
        reports.generate_report(
            ServiceContext(root_dir=tmp_path), "_ci_smoke", template="summary", run_id="run1"
        )
    assert refusal.value.status_code == 409
    assert prior == {
        p.relative_to(report.parent): p.read_bytes()
        for p in report.parent.rglob("*")
        if p.is_file()
    }
