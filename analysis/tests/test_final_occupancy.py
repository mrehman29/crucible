"""Precise first-entry recovery, actual TCP/CLI, and intended identity mutants."""

import inspect
import json
import os
import re
import socket
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import pytest
import uvicorn
from crucible.api import routes_analysis
from crucible.api.app import create_app
from crucible.security import first_occupying_entry, occupancy_recovery
from crucible.service import ServiceContext, reports
from crucible.service import analysis as delivery

from analysis import _io

from ._bounded_round4 import bounded_io_test, consumer_ready
from .test_captured_round3 import install, snapshot
from .test_errors_round4 import fixture as fixture
from .test_report_bundle import REPO_ROOT


@contextmanager
def tcp(ctx):
    application = create_app(ctx=ctx, allowed_hosts=["127.0.0.1"])
    ready = threading.Event()

    class Observed(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            ready.set()

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = Observed(uvicorn.Config(application, log_level="error"))
    thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
    thread.start()

    def request(path, payload=None):
        consumer_ready(f"TCP {'POST' if payload is not None else 'GET'} {path}")
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        try:
            response = urllib.request.urlopen(req, timeout=8)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            return response.status, response.read(), dict(response.headers)

    try:
        assert ready.wait(10), "owned TCP server setup failed"
        yield request
    finally:
        server.should_exit = True
        thread.join(10)
        listener.close()
        assert not thread.is_alive(), "owned TCP server not reaped"


def exact_entry(body):
    match = re.search(r"Remove or rename `([^`]+)` under the configured results directory", body)
    assert match, body
    return match[1]


def cli(root, action="report", run="run1"):
    args = [
        sys.executable,
        "-I",
        "-c",
        f"import sys;sys.path.insert(0,{str(REPO_ROOT)!r});import crucible.cli;"
        f"assert crucible.cli.__file__.startswith({str(REPO_ROOT)!r});crucible.cli.main()",
        action,
        "--study",
        "_ci_smoke",
    ]
    if run is not None:
        args += ["--run-id", run]
    args += ["--force"] if action == "analyze" else ["--template", "summary"]
    completed = subprocess.run(args, cwd=root, capture_output=True, text=True, timeout=30)
    return completed.returncode, " ".join((completed.stdout + completed.stderr).split())


@pytest.mark.parametrize(
    "relative",
    [
        "_ci_smoke",
        "_ci_smoke/analysis",
        "_ci_smoke/analysis/charts",
        "_ci_smoke/analysis/summary.json",
    ],
)
@pytest.mark.parametrize("kind", ["file", "fifo", "socket", "directory"])
def test_first_entry_metadata_only(tmp_path, monkeypatch, relative, kind):
    root = tmp_path / "custom-results"
    path = root / relative
    path.parent.mkdir(parents=True)
    path.write_bytes(b"occupied")
    if kind != "file":
        install(path, kind, root / "not-used")

    def forbidden(*args, **kwargs):
        pytest.fail("occupancy classification opened/read input")

    monkeypatch.setattr(os, "open", forbidden)
    monkeypatch.setattr(Path, "read_bytes", forbidden)
    ref = relative if relative.endswith("summary.json") else f"{relative}/child/summary.json"
    valid = (relative.endswith("summary.json") and kind == "file") or (
        not relative.endswith("summary.json") and kind == "directory"
    )
    expected = None if valid else relative
    assert first_occupying_entry(root, ref) == expected
    if expected is not None:
        assert exact_entry(occupancy_recovery(expected, "validated command")) == expected


@pytest.mark.parametrize(
    "relative",
    [
        "_ci_smoke",
        "_ci_smoke/analysis",
        "_ci_smoke/analysis/summary.json",
    ],
)
@pytest.mark.parametrize("kind", ["fifo", "socket", "directory"])
@bounded_io_test
def test_required_summary_occupancy_tcp_cli(fixture, relative, kind):
    root, _, ctx = fixture
    target = root / "results" / relative
    saved = target.with_name(target.name + "-saved")
    target.rename(saved)
    target.write_bytes(b"placeholder")
    # A parent directory is valid: occupy parents with files instead.
    actual_kind = "file" if kind == "directory" and not relative.endswith("summary.json") else kind
    if actual_kind != "file":
        install(target, actual_kind, root / "unused")
    before = snapshot(root)
    with tcp(ctx) as request:
        paths = [
            "/api/analysis/_ci_smoke?run_id=run1",
            "/api/analysis/_ci_smoke/charts/suite_scores.png",
        ]
        if not relative.endswith("summary.json"):
            paths.append("/api/analysis/_ci_smoke/charts.zip")
        for path in paths:
            status, data, _ = request(path)
            text = data.decode()
            assert status == 409 and exact_entry(text) == relative
            assert str(root) not in text and "Errno" not in text
        for run in (None, "run1"):
            for template in ("summary", "leaderboard", "hypotheses", "limitations", "blog"):
                status, data, _ = request(
                    "/api/reports/_ci_smoke", {"template": template, "run_id": run}
                )
                text = data.decode()
                assert status == 409 and exact_entry(text) == relative
                assert ("--run-id run1" in text) == (run is not None)
                assert "then run" in text and str(root) not in text and "Errno" not in text
    for run in (None, "run1"):
        exit_code, text = cli(root, run=run)
        assert exit_code == 1 and exact_entry(text) == relative
        assert ("--run-id run1" in text) == (run is not None)
    assert snapshot(root) == before
    target.rmdir() if actual_kind == "directory" else target.unlink()
    saved.rename(target)


@pytest.mark.parametrize("relative", ["_ci_smoke/analysis", "_ci_smoke/analysis/charts"])
def test_zip_and_analysis_exact_parent_mutant(fixture, monkeypatch, relative):
    root, _, ctx = fixture
    target = root / "results" / relative
    saved = target.with_name(target.name + "-saved")
    target.rename(saved)
    target.write_bytes(b"parent")
    with tcp(ctx) as request:
        for path in ("/api/analysis/_ci_smoke/charts.zip", "/api/analysis/_ci_smoke?run_id=run1"):
            status, data, _ = request(path)
            assert status == 409 and exact_entry(data.decode()) == relative
        original = _io.first_occupying_entry

        def wrong_parent(root, ref, **kwargs):
            if kwargs.get("directory"):
                return None
            found = original(root, ref, **kwargs)
            return ref if found is not None else None

        monkeypatch.setattr(_io, "first_occupying_entry", wrong_parent)
        status, data, _ = request("/api/analysis/_ci_smoke?run_id=run1")
        assert status == 409
        # A status-only test survives; the exact-entry invariant rejects the leaf.
        assert exact_entry(data.decode()) != relative
        monkeypatch.setattr(
            delivery,
            "first_occupying_entry",
            lambda root, ref, **kw: f"{ref}/analysis" if original(root, ref, **kw) else None,
        )
        status, data, _ = request("/api/analysis/_ci_smoke/charts.zip")
        assert status == 409 and exact_entry(data.decode()) != relative
    target.unlink()
    saved.rename(target)


def test_studies_alias_canonical_filename_and_intended_mutants(fixture, monkeypatch):
    root, _, ctx = fixture
    (root / "studies/alias").symlink_to(root / "studies/_ci_smoke")
    with tcp(ctx) as request:
        assert request("/api/analysis/alias/charts/suite_scores.png")[0] == 200
        status, _, headers = request("/api/analysis/alias/charts.zip")
        assert (
            status == 200
            and headers["content-disposition"] == 'attachment; filename="_ci_smoke-charts.zip"'
        )
        original = delivery._known_chart_study
        monkeypatch.setattr(
            delivery,
            "_known_chart_study",
            lambda context, name: name if original(context, name) else name,
        )
        assert request("/api/analysis/alias/charts/suite_scores.png")[0] == 404
        monkeypatch.setattr(delivery, "_known_chart_study", original)
        intercepted = []

        def skip_route_identity(context, study):
            if inspect.currentframe().f_back.f_globals.get("__name__") == routes_analysis.__name__:
                intercepted.append(True)
                return study
            return original(context, study)

        monkeypatch.setattr(delivery, "_known_chart_study", skip_route_identity)
        status, _, headers = request("/api/analysis/alias/charts.zip")
        assert intercepted and status == 200
        assert headers["content-disposition"] == 'attachment; filename="alias-charts.zip"'
    # Analysis alias/name-mismatch422 is a pre-existing policy FU, not changed here.
    with tcp(ctx) as request:
        assert request("/api/analysis/alias?run_id=run1")[0] == 422


def test_missing_corrupt_and_replaceable_link_controls(fixture):
    root, _, ctx = fixture
    summary = root / "results/_ci_smoke/analysis/summary.json"
    good = summary.read_bytes()
    for run in (None, "run1"):
        with tcp(ctx) as request:
            for variant in ("missing", "corrupt"):
                summary.unlink(missing_ok=True)
                if variant == "corrupt":
                    summary.write_bytes(b"\xff")
                status, data, _ = request(
                    "/api/reports/_ci_smoke", {"template": "summary", "run_id": run}
                )
                assert status == 409 and "Remove or rename" not in data.decode()
                assert ("--run-id run1" in data.decode()) == (run is not None)
    outside = root / "outside"
    outside.write_bytes(good)
    summary.unlink(missing_ok=True)
    summary.symlink_to(outside)
    assert cli(root, action="analyze")[0] == 0
    assert outside.read_bytes() == good and not summary.is_symlink()


@pytest.mark.parametrize("kind", ["fifo", "socket"])
@bounded_io_test
def test_nonregular_swap_after_metadata_before_descriptor(fixture, monkeypatch, kind):
    root, _, ctx = fixture
    summary = root / "results/_ci_smoke/analysis/summary.json"
    good = summary.read_bytes()
    original = os.open
    for consumer in ("report", "chart"):
        swapped = []

        def opening(path, flags, *args, _swapped=swapped, **kwargs):
            if Path(path) == summary and not _swapped:
                _swapped.append(True)
                install(summary, kind, root / "unused")
            return original(path, flags, *args, **kwargs)

        monkeypatch.setattr(os, "open", opening)
        with tcp(ctx) as request:
            if consumer == "report":
                status, data, _ = request(
                    "/api/reports/_ci_smoke", {"template": "summary", "run_id": "run1"}
                )
            else:
                status, data, _ = request("/api/analysis/_ci_smoke/charts/suite_scores.png")
        assert swapped and status == 409
        assert exact_entry(data.decode()) == "_ci_smoke/analysis/summary.json"
        monkeypatch.setattr(os, "open", original)
        summary.unlink()
        summary.write_bytes(good)


def test_root_entry_and_content_boundary_controls(tmp_path):
    root = tmp_path / "custom-results"
    root.write_bytes(b"root")
    assert first_occupying_entry(root, "_ci_smoke/analysis/summary.json") == "."
    text = occupancy_recovery(".", "validated")
    assert text == "Remove or rename the configured results directory, then run `validated`"
    assert str(root) not in text and "/." not in text


@pytest.mark.parametrize(
    "entry,status", [("fact_check.md", 409), ("summary.md", 403), ("charts", 403)]
)
def test_report_link_status_policy(fixture, entry, status):
    root, report, ctx = fixture
    path = report.parent / entry
    saved = path.with_name(path.name + "-saved")
    path.rename(saved)
    path.symlink_to(saved)
    before = snapshot(root)
    with tcp(ctx) as request:
        actual, _, _ = request("/api/reports/_ci_smoke", {"template": "summary", "run_id": "run1"})
        assert actual == status
    assert snapshot(root) == before
    path.unlink()
    saved.rename(path)


def restore_base_function(module, name, monkeypatch):
    paths = {
        (
            "crucible.service.reports",
            "_generate_report",
        ): "acb7fd5_crucible_service_reports__generate_report.py",
        (
            "crucible.service.analysis",
            "get_chart_bytes",
        ): "acb7fd5_crucible_service_analysis_get_chart_bytes.py",
    }
    source = (
        Path(__file__).parent / "fixtures/historical" / paths[(module.__name__, name)]
    ).read_text()
    namespace = dict(module.__dict__)
    exec("\n".join(source.splitlines()[1:]), namespace)
    monkeypatch.setattr(module, name, namespace[name])


def test_original_force_only_recovery_mutants(fixture, monkeypatch):
    root, _, ctx = fixture
    summary = root / "results/_ci_smoke/analysis/summary.json"
    summary.unlink()
    summary.mkdir()
    with tcp(ctx) as request:
        for path, payload in (
            ("/api/reports/_ci_smoke", {"template": "summary", "run_id": "run1"}),
            ("/api/analysis/_ci_smoke/charts/suite_scores.png", None),
        ):
            status, data, _ = request(path, payload)
            assert status == 409 and exact_entry(data.decode()) == "_ci_smoke/analysis/summary.json"
        restore_base_function(reports, "_generate_report", monkeypatch)
        restore_base_function(delivery, "get_chart_bytes", monkeypatch)
        for path, payload in (
            ("/api/reports/_ci_smoke", {"template": "summary", "run_id": "run1"}),
            ("/api/analysis/_ci_smoke/charts/suite_scores.png", None),
        ):
            status, data, _ = request(path, payload)
            assert (
                status == 409
                and "Remove or rename" not in data.decode()
                and "--force" in data.decode()
            )


def test_actual_cli_recovery_after_manual_rename(fixture):
    root, _, _ = fixture
    summary = root / "results/_ci_smoke/analysis/summary.json"
    summary.unlink()
    summary.mkdir()
    for action in ("report", "analyze"):
        code, message = cli(root, action=action)
        assert code == 1 and exact_entry(message) == "_ci_smoke/analysis/summary.json"
    summary.rename(summary.with_name("occupied-saved"))
    assert cli(root, action="analyze")[0] == 0
    assert cli(root)[0] == 0


def test_configured_results_root_is_not_a_descendant(fixture):
    root, _, _ = fixture
    custom = root / "custom-results"
    custom.write_bytes(b"occupied root")
    ctx = ServiceContext(root_dir=root, results_dir=custom)
    with tcp(ctx) as request:
        for path, payload in (
            ("/api/analysis/_ci_smoke?run_id=run1", None),
            ("/api/analysis/_ci_smoke/charts.zip", None),
            ("/api/analysis/_ci_smoke/charts/suite_scores.png", None),
            ("/api/reports/_ci_smoke", {"template": "summary", "run_id": "run1"}),
        ):
            status, data, _ = request(path, payload)
            assert status == 409
            assert "Remove or rename the configured results directory, then run" in data.decode()
            assert str(root) not in data.decode()


@pytest.mark.parametrize("role", ["template", "preview", "zip", "chart"])
@bounded_io_test
def test_reader_after_metadata_fifo_safe_control(fixture, monkeypatch, role):
    import shutil

    root, report, ctx = fixture
    if role == "template":
        shutil.copytree(REPO_ROOT / "report/templates", root / "report/templates")
        target = root / "report/templates/summary.md.j2"
    elif role == "preview":
        target = report
    elif role == "zip":
        target = root / "results/_ci_smoke/analysis/charts/manifest.json"
    else:
        target = root / "results/_ci_smoke/analysis/summary.json"
    original = os.open
    swapped = []

    def opening(path, flags, *args, **kwargs):
        if Path(path) == target and not swapped:
            swapped.append(True)
            target.unlink()
            os.mkfifo(target)
        return original(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", opening)
    with tcp(ctx) as request:
        if role == "template":
            status, _, _ = request(
                "/api/reports/_ci_smoke", {"template": "summary", "run_id": "run1"}
            )
        elif role == "preview":
            status, _, _ = request("/api/reports/_ci_smoke/run1/summary.md")
        elif role == "zip":
            status, _, _ = request("/api/analysis/_ci_smoke/charts.zip")
        else:
            status, _, _ = request("/api/analysis/_ci_smoke/charts/suite_scores.png")
    assert swapped and status == (422 if role == "template" else 409)


def test_unknown_and_escaping_studies_alias_controls(fixture):
    root, _, ctx = fixture
    outside = root / "outside-study-config"
    outside.mkdir()
    (outside / "study.yaml").write_bytes((root / "studies/_ci_smoke/study.yaml").read_bytes())
    (root / "studies/escape").symlink_to(outside)
    with tcp(ctx) as request:
        for name, expected in (("unknown", 404), ("escape", 403)):
            for suffix in ("charts.zip", "charts/suite_scores.png"):
                status, data, _ = request(f"/api/analysis/{name}/{suffix}")
                assert status == expected and name not in data.decode()
                assert str(root) not in data.decode()
