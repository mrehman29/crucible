"""Actual HTTP/CLI controls for the consolidated generated-evidence IO class."""

import hashlib
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from crucible.api.app import create_app
from crucible.service import ServiceContext, reports
from fastapi.testclient import TestClient

import analysis

from ._bounded_round4 import bounded_io_test, consumer_ready
from .test_report_bundle import REPO_ROOT, _summary_report, bundle_tool


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    ctx = ServiceContext(root_dir=tmp_path)
    return tmp_path, report, ctx


def snapshot(root):
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in (root / "report").rglob("*")
        if p.is_file() and not p.is_symlink()
    }


def client(ctx):
    class ObservedClient(TestClient):
        def request(self, method, url, *args, **kwargs):
            consumer_ready(f"HTTP {method} {url}")
            return super().request(method, url, *args, **kwargs)

    return ObservedClient(
        create_app(ctx=ctx, allowed_hosts=["testserver"]), raise_server_exceptions=False
    )


def install(path, kind, outside):
    path.unlink()
    if kind == "symlink":
        path.symlink_to(outside)
    elif kind == "fifo":
        os.mkfifo(path)
    elif kind == "socket":
        previous = Path.cwd()
        try:
            os.chdir(path.parent)
            with socket.socket(socket.AF_UNIX) as sock:
                sock.bind(path.name)
        finally:
            os.chdir(previous)
    else:
        path.mkdir()


@pytest.mark.parametrize("capture", [False, True])
def test_external_aliases_and_continued_root_checks(fixture, capture):
    root, report, _ = fixture
    outside = root / "outside"
    outside.mkdir()
    (outside / "chosen.md").symlink_to(report)
    (outside / "dir").symlink_to(report.parent.parent)
    (root / "ancestor").symlink_to(root / "report")
    (report.parent / "inner.md").symlink_to(report)
    selections = [
        (report, 0),
        (outside / "chosen.md", 1),
        (outside / "dir" / report.parent.name / report.name, 1),
        (root / "ancestor" / report.relative_to(root / "report"), 0),
        (root / "ancestor" / report.parent.relative_to(root / "report") / "inner.md", 1),
    ]
    for index, (selected, expected) in enumerate(selections):
        output = root / f"out-{index}"
        args = [
            sys.executable,
            str(REPO_ROOT / "scripts/report_bundle.py"),
            "--root",
            str(root),
            "--report",
            str(selected),
        ]
        args += (
            ["--capture-review", str(output)]
            if capture
            else [
                "--out",
                str(output),
                "--expected-report-sha256",
                hashlib.sha256(report.read_bytes()).hexdigest(),
            ]
        )
        result = subprocess.run(args, capture_output=True, text=True, timeout=20)
        assert result.returncode == expected, result.stderr
        assert output.exists() == (expected == 0)
        assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    "destination",
    [
        "summary.json",
        "leaderboard.md",
        "hypotheses.md",
        "surprises.md",
        "charts/manifest.json",
    ],
)
@pytest.mark.parametrize("kind", ["directory", "fifo", "socket"])
def test_occupied_destinations_refuse_before_any_write_http(fixture, destination, kind):
    root, _, ctx = fixture
    directory = root / "results/_ci_smoke/analysis"
    path = directory / destination
    outside = root / "outside"
    outside.write_bytes(b"sentinel")
    install(path, kind, outside)
    prior = {
        p.relative_to(directory).as_posix(): p.read_bytes()
        for p in directory.rglob("*")
        if p.is_file() and not p.is_symlink()
    }
    with client(ctx) as http:
        response = http.get("/api/analysis/_ci_smoke?run_id=run1&force=true")
    assert response.status_code == 409, response.text
    assert destination in response.text
    assert "--run-id run1 --force" in response.text
    assert str(root) not in response.text and "Errno" not in response.text
    assert prior == {
        p.relative_to(directory).as_posix(): p.read_bytes()
        for p in directory.rglob("*")
        if p.is_file() and not p.is_symlink()
    }


@pytest.mark.parametrize("kind", ["symlink", "fifo", "directory", "socket"])
@pytest.mark.parametrize("consumer", ["report", "chart", "preview", "zip_manifest", "zip_chart"])
@bounded_io_test
def test_static_unsafe_inputs_http(fixture, consumer, kind):
    root, report, ctx = fixture
    directory = root / "results/_ci_smoke/analysis"
    paths = {
        "report": directory / "summary.json",
        "chart": directory / "summary.json",
        "preview": report,
        "zip_manifest": directory / "charts/manifest.json",
        "zip_chart": directory / "charts/suite_scores.png",
    }
    path = paths[consumer]
    outside = root / "outside-input"
    outside.write_bytes(path.read_bytes())
    install(path, kind, outside)
    before = snapshot(root)
    with client(ctx) as http:
        if consumer == "report":
            response = http.post(
                "/api/reports/_ci_smoke", json={"template": "summary", "run_id": "run1"}
            )
        elif consumer == "chart":
            response = http.get("/api/analysis/_ci_smoke/charts/suite_scores.svg")
        elif consumer == "preview":
            response = http.get("/api/reports/_ci_smoke/run1/summary.md")
        else:
            response = http.get("/api/analysis/_ci_smoke/charts.zip")
    assert response.status_code in (403, 409), response.text
    assert snapshot(root) == before
    assert outside.read_bytes()


@pytest.mark.parametrize("run", [None, "run1"])
def test_summary_recovery_scope(fixture, run):
    root, _, ctx = fixture
    (root / "results/_ci_smoke/analysis/summary.json").write_bytes(b"\xff")
    with client(ctx) as http:
        response = http.post("/api/reports/_ci_smoke", json={"template": "summary", "run_id": run})
    assert response.status_code == 409
    assert ("--run-id run1" in response.text) == (run is not None)
    assert "--force" in response.text


@pytest.mark.parametrize("kind", ["symlink", "fifo", "utf8"])
@bounded_io_test
def test_template_native_sources_are_typed(fixture, kind):
    root, _, ctx = fixture
    import shutil

    shutil.copytree(REPO_ROOT / "report/templates", root / "report/templates")
    directory = root / "report/templates"
    template = directory / "limitations.md.j2"
    for directive in (
        '{% include "piece.j2" %}',
        '{% import "piece.j2" as p %}',
        '{% extends "piece.j2" %}',
    ):
        template.write_text(directive)
        piece = directory / "piece.j2"
        piece.write_text("valid")
        outside = root / "outside-template"
        outside.write_text("valid")
        if kind == "utf8":
            piece.write_bytes(b"\xff")
        else:
            install(piece, kind, outside)
        before = snapshot(root)
        with client(ctx) as http:
            response = http.post(
                "/api/reports/_ci_smoke", json={"template": "limitations", "run_id": "run1"}
            )
        assert response.status_code == 422, response.text
        assert snapshot(root) == before
        piece.unlink()


def restore_function(module, name, monkeypatch):
    """Restore a checked-in historical mutation, independent of Git object availability."""
    paths = {
        ("scripts.report_bundle", "_collect"): "f4d0e50_scripts_report_bundle__collect.py",
        ("report_bundle_tool", "_collect"): "f4d0e50_scripts_report_bundle__collect.py",
        ("analysis", "analyze_study"): "f4d0e50_analysis___init___analyze_study.py",
        (
            "crucible.service.reports",
            "_generate_report",
        ): "f4d0e50_crucible_service_reports__generate_report.py",
        (
            "crucible.service.reports",
            "get_report",
        ): "f4d0e50_crucible_service_reports_get_report.py",
        ("analysis.charts", "_summary"): "f4d0e50_analysis_charts__summary.py",
        (
            "crucible.service.analysis",
            "get_charts_zip",
        ): "f4d0e50_crucible_service_analysis_get_charts_zip.py",
        ("analysis", "_charts_are_complete"): "f4d0e50_analysis___init____charts_are_complete.py",
    }
    source = (
        Path(__file__).parent / "fixtures/historical" / paths[(module.__name__, name)]
    ).read_text()
    namespace = dict(module.__dict__)
    exec(compile("\n".join(source.splitlines()[1:]), "historical-mutation", "exec"), namespace)
    monkeypatch.setattr(module, name, namespace[name])


def test_original_alias_mutation_is_detected(fixture, monkeypatch):
    root, report, _ = fixture
    selected = root / "outside.md"
    selected.symlink_to(report)
    with pytest.raises(bundle_tool.BundleError):
        bundle_tool._collect(root, str(selected), None)
    restore_function(bundle_tool, "_collect", monkeypatch)
    assert bundle_tool._collect(root, str(selected), None)


def test_valid_cache_spy_and_unsafe_cache_recomputes(fixture, monkeypatch):
    root, _, ctx = fixture
    from crucible.service.analysis import get_analysis

    original = analysis.analyze_dataset
    calls = []

    def spy(*args, **kwargs):
        calls.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(analysis, "analyze_dataset", spy)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    assert not calls
    summary = root / "results/_ci_smoke/analysis/summary.json"
    outside = root / "outside-cache"
    good = summary.read_bytes()
    outside.write_bytes(good)
    summary.unlink()
    summary.symlink_to(outside)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    assert len(calls) == 1 and not summary.is_symlink()
    assert outside.read_bytes() == good


def test_template_capture_once_and_missing_only_enoent(tmp_path, monkeypatch):
    from jinja2 import Environment, TemplateNotFound

    (tmp_path / "main.j2").write_text('{% include "piece.j2" %}{% include "piece.j2" %}')
    (tmp_path / "piece.j2").write_text("captured")
    loader = reports._CapturedTemplates(tmp_path)
    seen = []
    original = reports._read_template_bytes

    def read(path):
        seen.append(path.name)
        data = original(path)
        if path.name == "piece.j2":
            path.write_text("changed")
        return data

    monkeypatch.setattr(reports, "_read_template_bytes", read)
    assert Environment(loader=loader).get_template("main.j2").render() == "capturedcaptured"
    assert seen.count("piece.j2") == 1
    assert loader.digests["piece.j2"] == hashlib.sha256(b"captured").hexdigest()
    with pytest.raises(TemplateNotFound):
        loader.get_source(Environment(), "missing.j2")


@pytest.mark.parametrize("consumer", ["report", "chart", "preview", "zip_manifest", "zip_chart"])
@pytest.mark.parametrize("kind", ["symlink", "fifo"])
@bounded_io_test
def test_swap_at_descriptor_open_http(fixture, monkeypatch, consumer, kind):
    root, report, ctx = fixture
    directory = root / "results/_ci_smoke/analysis"
    target = {
        "report": directory / "summary.json",
        "chart": directory / "summary.json",
        "preview": report,
        "zip_manifest": directory / "charts/manifest.json",
        "zip_chart": directory / "charts/suite_scores.png",
    }[consumer]
    outside = root / "outside-swap"
    good = target.read_bytes()
    outside.write_bytes(good)
    original = os.open
    swapped = []

    def opening(path, flags, *args, **kwargs):
        if Path(path) == target and not swapped:
            swapped.append(True)
            install(target, kind, outside)
        return original(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", opening)
    with client(ctx) as http:
        if consumer == "report":
            response = http.post(
                "/api/reports/_ci_smoke", json={"template": "summary", "run_id": "run1"}
            )
        elif consumer == "preview":
            response = http.get("/api/reports/_ci_smoke/run1/summary.md")
        elif consumer == "chart":
            response = http.get("/api/analysis/_ci_smoke/charts/suite_scores.svg")
        else:
            response = http.get("/api/analysis/_ci_smoke/charts.zip")
    assert swapped and response.status_code == 409, response.text
    assert outside.read_bytes() == good


def test_unsafe_completeness_manifest_recomputes(fixture, monkeypatch):
    root, _, ctx = fixture
    from crucible.service.analysis import get_analysis

    manifest = root / "results/_ci_smoke/analysis/charts/manifest.json"
    good = manifest.read_bytes()
    outside = root / "outside-manifest"
    outside.write_bytes(good)
    manifest.unlink()
    manifest.symlink_to(outside)
    calls = []
    original = analysis.analyze_dataset

    def spy(*args, **kwargs):
        calls.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(analysis, "analyze_dataset", spy)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    assert calls == [True] and not manifest.is_symlink()
    assert outside.read_bytes() == good


def test_destination_preflight_restored_mutation(fixture, monkeypatch):
    from crucible.service import ServiceError
    from crucible.service.analysis import get_analysis

    root, _, ctx = fixture
    path = root / "results/_ci_smoke/analysis/summary.json"
    path.unlink()
    path.mkdir()
    with pytest.raises(ServiceError) as caught:
        get_analysis(ctx, "_ci_smoke", run_id="run1")
    assert caught.value.status_code == 409
    monkeypatch.setattr(analysis, "preflight_artifact_destinations", lambda *a: None)
    monkeypatch.setattr(analysis.stats, "preflight_artifact_destinations", lambda *a: None)
    # Round4 guards the service before lock creation and direct chart rendering too.
    # Restore every preflight layer to reproduce the original partial-write failure.
    monkeypatch.setattr(analysis._io, "preflight_artifact_destinations", lambda *a: None)
    monkeypatch.setattr(analysis.charts, "preflight_artifact_destinations", lambda *a: None)
    with pytest.raises(ServiceError) as caught:
        get_analysis(ctx, "_ci_smoke", run_id="run1")
    assert caught.value.status_code == 500


def test_cache_restored_read_mutation(fixture, monkeypatch):
    root, _, ctx = fixture
    from crucible.service.analysis import get_analysis

    summary = root / "results/_ci_smoke/analysis/summary.json"
    outside = root / "outside-cache"
    outside.write_bytes(summary.read_bytes())
    summary.unlink()
    summary.symlink_to(outside)
    monkeypatch.setattr(
        analysis, "analyze_dataset", lambda *a, **k: pytest.fail("mutant recomputed")
    )
    restore_function(analysis, "analyze_study", monkeypatch)
    assert get_analysis(ctx, "_ci_smoke", run_id="run1")
    assert summary.is_symlink()  # restored unsafe reader reuses the followed target


@pytest.mark.parametrize("consumer", ["report", "chart", "preview", "zip_manifest", "zip_chart"])
def test_captured_descriptor_identity_and_restored_reader_mutation(fixture, monkeypatch, consumer):
    from crucible.service import analysis as service_analysis

    import analysis.charts

    root, report, ctx = fixture
    directory = root / "results/_ci_smoke/analysis"
    target = {
        "report": directory / "summary.json",
        "chart": directory / "summary.json",
        "preview": report,
        "zip_manifest": directory / "charts/manifest.json",
        "zip_chart": directory / "charts/suite_scores.png",
    }[consumer]
    good = target.read_bytes()
    original = os.open
    replaced = []

    def opening(path, flags, *args, **kwargs):
        fd = original(path, flags, *args, **kwargs)
        if Path(path) == target and not replaced:
            replaced.append(True)
            target.unlink()
            target.write_bytes(b"invalid replacement")
        return fd

    module = (
        reports
        if consumer in ("report", "preview")
        else analysis.charts
        if consumer == "chart"
        else service_analysis
    )

    def request():
        with client(ctx) as http:
            if consumer == "report":
                return http.post(
                    "/api/reports/_ci_smoke", json={"template": "summary", "run_id": "run1"}
                )
            if consumer == "preview":
                return http.get("/api/reports/_ci_smoke/run1/summary.md")
            if consumer == "chart":
                return http.get("/api/analysis/_ci_smoke/charts/suite_scores.svg")
            return http.get("/api/analysis/_ci_smoke/charts.zip")

    monkeypatch.setattr(os, "open", opening)
    captured = request()
    assert captured.status_code == 200
    if consumer == "preview":
        assert captured.content == good
    if consumer in ("zip_manifest", "zip_chart"):
        import io
        import zipfile

        with zipfile.ZipFile(io.BytesIO(captured.content)) as archive:
            assert archive.read(target.name) == good
    assert replaced
    monkeypatch.setattr(os, "open", original)
    target.write_bytes(good)
    outside = root / "outside-mutant"
    outside.write_bytes(good)
    real_capture = module.read_regular_bytes

    def reader(path, **kwargs):
        if path == target:
            target.unlink()
            target.symlink_to(outside)
            return path.read_bytes()  # narrow restored check-then-follow reader
        return real_capture(path, **kwargs)

    monkeypatch.setattr(module, "read_regular_bytes", reader)
    assert request().status_code == 200
    assert target.is_symlink()  # violates the refusal asserted by the swap test


def test_configured_report_root_link_control(fixture):
    root, report, _ = fixture
    (root / "report").rename(root / "actual-report")
    (root / "report").symlink_to(root / "actual-report")
    assert bundle_tool._collect(root, str(report), None)


def test_template_restored_follow_reader_mutation(tmp_path, monkeypatch):
    from crucible.service import ServiceError
    from jinja2 import Environment

    piece = tmp_path / "piece.j2"
    piece.write_text("valid")
    outside = tmp_path.parent / f"{tmp_path.name}-external"
    outside.write_text("valid")
    original = reports._read_template_bytes

    def swapping(path):
        path.unlink()
        path.symlink_to(outside)
        return original(path)

    monkeypatch.setattr(reports, "_read_template_bytes", swapping)
    with pytest.raises(ServiceError) as caught:
        reports._CapturedTemplates(tmp_path).get_source(Environment(), "piece.j2")
    assert caught.value.status_code == 422
    piece.unlink()
    piece.write_text("valid")

    def followed(path):
        path.unlink()
        path.symlink_to(outside)
        return path.read_bytes()

    monkeypatch.setattr(reports, "_read_template_bytes", followed)
    assert reports._CapturedTemplates(tmp_path).get_source(Environment(), "piece.j2")[0] == "valid"
    outside.unlink()


def test_link_below_root_cannot_reenter_permitted_ancestor(fixture):
    root, report, _ = fixture
    link = report.parent / "back"
    link.symlink_to(root / "report")
    selected = link / report.relative_to(root / "report")
    with pytest.raises(bundle_tool.BundleError, match="symlink"):
        bundle_tool._collect(root, str(selected), None)


def test_template_intermediate_link_refused(tmp_path):
    from crucible.service import ServiceError
    from jinja2 import Environment

    directory = tmp_path / "real"
    directory.mkdir()
    (directory / "piece.j2").write_text("valid")
    (tmp_path / "linked").symlink_to(directory)
    with pytest.raises(ServiceError) as caught:
        reports._CapturedTemplates(tmp_path).get_source(Environment(), "linked/piece.j2")
    assert caught.value.status_code == 422


@pytest.mark.parametrize(
    "destination",
    [
        "summary.json",
        "leaderboard.md",
        "hypotheses.md",
        "surprises.md",
        "charts/manifest.json",
    ],
)
def test_symlink_destinations_replace_only_entry_and_cli_refusals(fixture, destination):
    root, _, ctx = fixture
    from crucible.service.analysis import get_analysis

    path = root / "results/_ci_smoke/analysis" / destination
    outside = root / "external-destination"
    outside.write_bytes(b"unchanged")
    install(path, "symlink", outside)
    get_analysis(ctx, "_ci_smoke", run_id="run1", force=True)
    assert not path.is_symlink() and path.is_file()
    assert outside.read_bytes() == b"unchanged"
    path.unlink()
    path.mkdir()
    env = dict(os.environ, PYTHONPATH=str(REPO_ROOT))
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from crucible.cli import main; main()",
            "analyze",
            "--study",
            "_ci_smoke",
            "--run-id",
            "run1",
            "--force",
        ],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert "Traceback" not in result.stderr
    assert destination in result.stderr + result.stdout
    # Rich may wrap the correctly scoped command across console lines.
    assert "--run-id run1 --force" in " ".join((result.stderr + result.stdout).split())


@pytest.mark.parametrize("name", ["summary.json", "charts/manifest.json"])
def test_cache_open_swap_and_missing_recompute_control(fixture, monkeypatch, name):
    from crucible.service.analysis import get_analysis

    root, _, ctx = fixture
    target = root / "results/_ci_smoke/analysis" / name
    good = target.read_bytes()
    outside = root / "cache-swap-target"
    outside.write_bytes(good)
    calls = []
    original_analyze = analysis.analyze_dataset

    def spy(*args, **kwargs):
        calls.append(True)
        return original_analyze(*args, **kwargs)

    monkeypatch.setattr(analysis, "analyze_dataset", spy)
    original_open = os.open
    swapped = []

    def opening(path, flags, *args, **kwargs):
        if Path(path) == target and not swapped:
            swapped.append(True)
            target.unlink()
            target.symlink_to(outside)
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", opening)
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    assert swapped and calls == [True]
    assert outside.read_bytes() == good and not target.is_symlink()
    monkeypatch.setattr(os, "open", original_open)
    target.unlink()
    get_analysis(ctx, "_ci_smoke", run_id="run1")
    assert calls == [True, True] and target.is_file()


@pytest.mark.parametrize("consumer", ["report", "chart", "preview", "zip_manifest", "zip_chart"])
def test_each_consumer_original_base_follow_defect(fixture, monkeypatch, consumer):
    from crucible.service import analysis as service_analysis

    import analysis.charts

    root, report, ctx = fixture
    directory = root / "results/_ci_smoke/analysis"
    target = {
        "report": directory / "summary.json",
        "chart": directory / "summary.json",
        "preview": report,
        "zip_manifest": directory / "charts/manifest.json",
        "zip_chart": directory / "charts/suite_scores.png",
    }[consumer]
    other = target.parent / "other-input"
    other.write_bytes(target.read_bytes())
    install(target, "symlink", other)

    def request():
        with client(ctx) as http:
            if consumer == "report":
                return http.post(
                    "/api/reports/_ci_smoke", json={"template": "summary", "run_id": "run1"}
                )
            if consumer == "chart":
                return http.get("/api/analysis/_ci_smoke/charts/suite_scores.svg")
            if consumer == "preview":
                return http.get("/api/reports/_ci_smoke/run1/summary.md")
            return http.get("/api/analysis/_ci_smoke/charts.zip")

    assert request().status_code in (403, 409)
    if consumer == "report":
        restore_function(reports, "_generate_report", monkeypatch)
        restore_function(analysis.charts, "_summary", monkeypatch)
    elif consumer == "preview":
        restore_function(reports, "get_report", monkeypatch)
    elif consumer == "chart":
        restore_function(analysis.charts, "_summary", monkeypatch)
    else:
        restore_function(service_analysis, "get_charts_zip", monkeypatch)
    assert request().status_code == 200  # the exact base function follows the selected link


def test_report_summary_refusal_all_templates_and_scopes(fixture):
    root, _, ctx = fixture
    path = root / "results/_ci_smoke/analysis/summary.json"
    outside = root / "outside-summary"
    outside.write_bytes(path.read_bytes())
    install(path, "symlink", outside)
    before = snapshot(root)
    with client(ctx) as http:
        for template in ("summary", "leaderboard", "hypotheses", "limitations", "blog"):
            for run in (None, "run1"):
                response = http.post(
                    "/api/reports/_ci_smoke", json={"template": template, "run_id": run}
                )
                assert response.status_code == 409
                assert ("--run-id run1" in response.text) == (run is not None)
    assert snapshot(root) == before


def test_completeness_manifest_original_follow_mutation(fixture, monkeypatch):
    root, _, _ = fixture
    directory = root / "results/_ci_smoke/analysis"
    manifest = directory / "charts/manifest.json"
    outside = root / "other-manifest"
    outside.write_bytes(manifest.read_bytes())
    install(manifest, "symlink", outside)
    assert not analysis._charts_are_complete(directory)
    restore_function(analysis, "_charts_are_complete", monkeypatch)
    assert analysis._charts_are_complete(directory)
