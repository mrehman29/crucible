import os

import pytest
from crucible.security import read_regular_bytes
from scripts.report_bundle import BundleError, _read_regular_inside, _utf8


def test_regular_capture_control_and_size(tmp_path):
    path = tmp_path / "input"
    path.write_bytes(b"captured")
    assert read_regular_bytes(path) == b"captured"
    with pytest.raises(ValueError, match="size"):
        read_regular_bytes(path, max_bytes=2)


@pytest.mark.parametrize("kind", ["fifo", "symlink", "directory"])
def test_special_capture_refused(tmp_path, kind):
    path = tmp_path / "input"
    if kind == "fifo":
        os.mkfifo(path)
    elif kind == "symlink":
        target = tmp_path / "target"
        target.write_bytes(b"target")
        path.symlink_to(target)
    else:
        path.mkdir()
    with pytest.raises((OSError, ValueError)):
        read_regular_bytes(path)
    with pytest.raises(BundleError):
        _read_regular_inside(tmp_path, "input")


def test_utf8_capture_refusal():
    with pytest.raises(BundleError, match="UTF-8"):
        _utf8(b"\xff", "fact_check.md")
    assert _utf8(b"control", "fact_check.md") == "control"


@pytest.mark.parametrize("kind", ["fifo", "symlink"])
def test_swap_after_check_refused(tmp_path, monkeypatch, kind):
    from scripts import report_bundle

    path = tmp_path / "input"
    path.write_bytes(b"original")
    check = report_bundle._regular_file_inside

    def swap(folder, relative):
        checked = check(folder, relative)
        path.unlink()
        if kind == "fifo":
            os.mkfifo(path)
        else:
            target = tmp_path / "target"
            target.write_bytes(b"other")
            path.symlink_to(target)
        return checked

    monkeypatch.setattr(report_bundle, "_regular_file_inside", swap)
    with pytest.raises(BundleError):
        report_bundle._read_regular_inside(tmp_path, "input")


@pytest.mark.parametrize("kind", ["fifo", "symlink", "utf8"])
def test_producer_sidecar_refusal_preserves_artifacts(tmp_path, monkeypatch, kind):
    from crucible.service import ServiceContext, ServiceError, reports
    from crucible.service.analysis import get_analysis

    from .test_reports import _fixture_root

    _fixture_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    folder = tmp_path / "report/_ci_smoke/run1"
    sidecar = folder / "fact_check.md"
    before = {
        p.relative_to(folder): p.read_bytes()
        for p in folder.rglob("*")
        if p.is_file() and p != sidecar
    }
    sidecar.unlink()
    if kind == "fifo":
        os.mkfifo(sidecar)
    elif kind == "symlink":
        target = tmp_path / "target"
        target.write_bytes(b"outside")
        sidecar.symlink_to(target)
    else:
        sidecar.write_bytes(b"\xff")
    with pytest.raises(ServiceError) as refused:
        reports.generate_report(ctx, "_ci_smoke", template="summary", run_id="run1")
    assert refused.value.status_code == 409
    after = {
        p.relative_to(folder): p.read_bytes()
        for p in folder.rglob("*")
        if p.is_file() and p != sidecar
    }
    assert before == after
    if kind == "utf8":
        assert sidecar.read_bytes() == b"\xff"
    elif kind == "symlink":
        assert sidecar.is_symlink()
        assert target.read_bytes() == b"outside"
    else:
        import stat

        assert stat.S_ISFIFO(sidecar.lstat().st_mode)
