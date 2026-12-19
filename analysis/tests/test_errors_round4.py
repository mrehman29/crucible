"""Error-stage, publication-order and bounded-liveness correction regressions."""

import errno
import os
import subprocess
import sys
from pathlib import Path

import pytest
from crucible.service import ServiceContext, ServiceError, reports
from crucible.service import analysis as delivery

import analysis
import analysis.charts

from ._bounded_round4 import bounded_call, bounded_io_test, consumer_ready
from .test_captured_round3 import client, install, restore_function, snapshot
from .test_report_bundle import REPO_ROOT, _summary_report, bundle_tool


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    report, _ = _summary_report(tmp_path)
    return tmp_path, report, ServiceContext(root_dir=tmp_path)


def safe(response, root, status):
    assert response.status_code == status, response.text
    assert str(root) not in response.text
    assert "Errno" not in response.text


def test_capture_render_stage_and_missing_recovery(fixture, monkeypatch):
    root, _, ctx = fixture
    with client(ctx) as http:
        for chart in analysis.charts.CHART_IDS:
            response = http.get(f"/api/analysis/_ci_smoke/charts/{chart}.png")
            assert response.status_code in (200, 422), response.text
            if response.status_code == 422:
                assert "not applicable" in response.text and "--force" not in response.text
        summary = root / "results/_ci_smoke/analysis/summary.json"
        original = summary.read_bytes()
        summary.unlink()
        response = http.get("/api/analysis/_ci_smoke/charts/suite_scores.png")
        safe(response, root, 404)
        assert "crucible analyze --study _ci_smoke --force" in response.text
        summary.write_bytes(b"\xff")
        safe(http.get("/api/analysis/_ci_smoke/charts/suite_scores.png"), root, 409)
        summary.write_bytes(original)

        def unexpected(**kwargs):
            raise OSError(f"[Errno 5] unexpected {root}")

        monkeypatch.setattr(delivery, "get_chart", lambda name: unexpected)
        safe(http.get("/api/analysis/_ci_smoke/charts/suite_scores.png"), root, 500)


@pytest.mark.parametrize(
    "suffix,status", [("summary.md/x", 404), ("absent.md", 404), ("x" * 300, 422)]
)
def test_preview_lexical_errors(fixture, suffix, status):
    root, _, ctx = fixture
    with client(ctx) as http:
        safe(http.get(f"/api/reports/_ci_smoke/run1/{suffix}"), root, status)


@pytest.mark.parametrize(
    "error,status", [(PermissionError("private"), 403), (OSError(errno.EIO, "private"), 409)]
)
def test_preview_selector_oserror_mapping(fixture, monkeypatch, error, status):
    root, _, ctx = fixture
    monkeypatch.setattr(reports, "regular_input_path", lambda *a: (_ for _ in ()).throw(error))
    with client(ctx) as http:
        safe(http.get("/api/reports/_ci_smoke/run1/summary.md"), root, status)


@pytest.mark.parametrize("name,status", [("unknown", 404), ("..", 403)])
def test_chart_zip_known_study_boundary(fixture, name, status):
    root, _, ctx = fixture
    for action in (
        lambda: delivery.get_chart_bytes(ctx, name, "suite_scores", "png"),
        lambda: delivery.get_charts_zip(ctx, name),
    ):
        with pytest.raises(ServiceError) as caught:
            action()
        assert caught.value.status_code == status
        assert name not in str(caught.value) and str(root) not in str(caught.value)
    with client(ctx) as http:
        safe(http.get("/api/analysis/unknown/charts.zip"), root, 404)


def test_contained_study_alias_and_manifestless_zip_control(fixture):
    root, _, ctx = fixture
    study = root / "results/_ci_smoke"
    actual = root / "results/.store/_ci_smoke"
    actual.parent.mkdir()
    study.rename(actual)
    study.symlink_to(actual)
    with client(ctx) as http:
        assert http.get("/api/analysis/_ci_smoke/charts/suite_scores.png").status_code == 200
        response = http.get("/api/analysis/_ci_smoke/charts.zip")
        assert response.status_code == 200
        assert (
            response.headers["content-disposition"] == 'attachment; filename="_ci_smoke-charts.zip"'
        )
    manifest = study / "analysis/charts/manifest.json"
    manifest.unlink()
    scratch = manifest.parent / "scratch"
    scratch.mkdir()
    (manifest.parent / "link").symlink_to(root / "no-input")
    os.mkfifo(manifest.parent / "pipe")
    with client(ctx) as http:
        response = http.get("/api/analysis/_ci_smoke/charts.zip")
        assert response.status_code == 200
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert not {"scratch", "link", "pipe"} & set(archive.namelist())


@pytest.mark.parametrize("run", [None, "run1"])
def test_all_incomplete_summary_copy(fixture, run):
    import json

    root, _, ctx = fixture
    summary = root / "results/_ci_smoke/analysis/summary.json"
    original = json.loads(summary.read_bytes())
    variants = [b"\xff", b"{}", b"[]", b"null", b'{"bad":Infinity}', b"[" * 120 + b"]" * 120]
    for key in (
        "study",
        "run_id",
        "stub",
        "total_results",
        "leaderboard",
        "comparisons",
        "hypotheses",
        "charts",
    ):
        variants.append(json.dumps({k: v for k, v in original.items() if k != key}).encode())
    variants.append(json.dumps(dict(original, stub=True)).encode())
    before = snapshot(root)
    with client(ctx) as http:
        for data in variants:
            summary.write_bytes(data)
            response = http.post(
                "/api/reports/_ci_smoke", json={"template": "summary", "run_id": run}
            )
            safe(response, root, 409)
            assert ("--run-id run1" in response.text) == (run is not None)
            assert "--force" in response.text
    assert snapshot(root) == before


@pytest.mark.parametrize("run", [None, "run1"])
def test_analysis_unexpected_fallback_scope(fixture, monkeypatch, run):
    root, _, ctx = fixture
    monkeypatch.setattr(
        analysis, "analyze_study", lambda **kw: (_ for _ in ()).throw(OSError(errno.EIO, str(root)))
    )
    with client(ctx) as http:
        url = "/api/analysis/_ci_smoke" + ("?run_id=run1" if run else "")
        response = http.get(url)
        safe(response, root, 500)
        assert ("--run-id run1" in response.text) == (run is not None)
        assert "--force" in response.text


@pytest.mark.parametrize("kind", ["directory", "fifo", "socket"])
@pytest.mark.parametrize("run", [None, "run1"])
def test_all_reserved_analysis_destinations_before_any_write(fixture, kind, run):
    root, _, ctx = fixture
    directory = root / "results/_ci_smoke/analysis"
    names = (
        "summary.json",
        "leaderboard.md",
        "hypotheses.md",
        "surprises.md",
        "charts/manifest.json",
    ) + tuple(
        f"charts/{chart}{suffix}"
        for chart in analysis.charts.CHART_IDS
        for suffix in (".png", ".svg", "_1080.png")
    )
    for name in names:
        path = directory / name
        original = path.read_bytes() if path.exists() else None
        if not path.exists():
            path.write_bytes(b"temporary control")
        install(path, kind, root / "unused")
        before = {
            p.relative_to(directory).as_posix(): p.read_bytes()
            for p in directory.rglob("*")
            if p.is_file()
        }
        with client(ctx) as http:
            response = http.get("/api/analysis/_ci_smoke" + ("?run_id=run1" if run else ""))
        safe(response, root, 409)
        assert name in response.text and "remove or rename" in response.text.lower()
        assert ("--run-id run1" in response.text) == (run is not None)
        assert before == {
            p.relative_to(directory).as_posix(): p.read_bytes()
            for p in directory.rglob("*")
            if p.is_file()
        }
        path.rmdir() if kind == "directory" else path.unlink()
        if original is not None:
            path.write_bytes(original)


@pytest.mark.parametrize("parent", ["analysis", "analysis/charts"])
@pytest.mark.parametrize("kind", ["file", "fifo"])
def test_analysis_parent_entries(fixture, parent, kind):
    root, _, ctx = fixture
    path = root / "results/_ci_smoke" / parent
    saved = path.with_name(path.name + "-saved")
    path.rename(saved)
    path.write_bytes(b"occupied") if kind == "file" else os.mkfifo(path)
    with client(ctx) as http:
        response = http.get("/api/analysis/_ci_smoke?run_id=run1")
        safe(response, root, 409)
        assert "remove or rename" in response.text.lower()
    path.unlink()
    saved.rename(path)


@pytest.mark.parametrize("entry", ["summary.md", "fact_check.md", "charts", "hashed"])
@pytest.mark.parametrize("kind", ["directory", "fifo", "socket"])
def test_report_destination_preflight(fixture, entry, kind):
    root, report, ctx = fixture
    if entry == "hashed":
        target = next((report.parent / "charts").glob("*.png"))
    else:
        target = report.parent / entry
    saved = target.with_name(target.name + "-saved")
    target.rename(saved)
    target.write_bytes(b"placeholder")
    install(target, kind, root / "unused")
    # A charts directory is valid; test its non-directory parent variants instead.
    if entry == "charts" and kind == "directory":
        target.rmdir()
        target.write_bytes(b"occupied parent")
    before = snapshot(root)
    with client(ctx) as http:
        response = http.post(
            "/api/reports/_ci_smoke", json={"template": "summary", "run_id": "run1"}
        )
    safe(response, root, 409)
    assert "remove or rename" in response.text
    assert snapshot(root) == before
    target.rmdir() if target.is_dir() else target.unlink()
    saved.rename(target)


def test_force_recovery_after_manual_rename_cli(fixture):
    root, _, _ = fixture
    summary = root / "results/_ci_smoke/analysis/summary.json"
    summary.unlink()
    summary.mkdir()
    launch = [
        sys.executable,
        "-I",
        "-c",
        f"import sys;sys.path.insert(0,{str(REPO_ROOT)!r});"
        f"import crucible.cli;assert crucible.cli.__file__.startswith({str(REPO_ROOT)!r});"
        "crucible.cli.main()",
        "analyze",
        "--study",
        "_ci_smoke",
        "--run-id",
        "run1",
        "--force",
    ]
    for _ in range(2):
        result = subprocess.run(launch, cwd=root, capture_output=True, text=True, timeout=30)
        assert result.returncode == 1
        diagnostic = result.stdout + result.stderr
        assert "remove or rename" in " ".join(diagnostic.split()).lower()
        assert str(root) not in diagnostic and "Errno" not in diagnostic
    summary.rename(summary.with_name("occupied-saved"))
    assert subprocess.run(launch, cwd=root, capture_output=True, timeout=30).returncode == 0


def test_missing_bundle_leaf_specific_cli(fixture):
    root, report, _ = fixture
    with pytest.raises(bundle_tool.BundleError, match="does not exist"):
        bundle_tool._collect(root, str(report.parent / "absent.md"), None)
    result = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts/report_bundle.py"),
            "--root",
            str(root),
            "--report",
            str(report.parent / "absent.md"),
            "--capture-review",
            str(root / "review"),
        ],
        capture_output=True,
        text=True,
        timeout=20,
        env=dict(os.environ, PYTHONPATH=str(REPO_ROOT)),
    )
    assert result.returncode == 1 and "does not exist" in result.stderr
    assert "Traceback" not in result.stderr and not (root / "review").exists()


@bounded_io_test
def test_report_idempotence_capture_and_swap(fixture, monkeypatch):
    root, report, ctx = fixture
    target = next((report.parent / "charts").glob("*.png"))
    data = target.read_bytes()
    reports._write_once(target, data)
    with pytest.raises(ServiceError):
        reports._write_once(target, b"different")
    original = os.open
    swapped = []

    def opening(path, flags, *args, **kwargs):
        if Path(path) == target and not swapped:
            swapped.append(True)
            target.unlink()
            os.mkfifo(target)
            consumer_ready("report chart equality descriptor")
        return original(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", opening)
    with pytest.raises(ServiceError) as caught:
        reports._write_once(target, data)
    assert swapped and caught.value.status_code == 409


def test_preserve_unsafe_ignore_missing_template_rule(tmp_path):
    from jinja2 import Environment

    (tmp_path / "main.j2").write_text('{% include "../unsafe.j2" ignore missing %}')
    with pytest.raises(ServiceError) as caught:
        Environment(loader=reports._CapturedTemplates(tmp_path)).get_template("main.j2").render()
    assert caught.value.status_code == 422


def test_narrow_base_error_mutations(fixture, monkeypatch):
    root, report, ctx = fixture
    with client(ctx) as http:
        safe(http.get("/api/reports/_ci_smoke/run1/summary.md/x"), root, 404)
        restore_function(reports, "get_report", monkeypatch)  # f4d lacks the new selector boundary
        assert http.get("/api/reports/_ci_smoke/run1/summary.md/x").status_code == 404
    source = subprocess.check_output(
        ["git", "show", "b139ec9:crucible/service/reports.py"], cwd=REPO_ROOT, text=True
    )
    import ast

    node = next(
        n
        for n in ast.parse(source).body
        if isinstance(n, ast.FunctionDef) and n.name == "get_report"
    )
    namespace = dict(reports.__dict__)
    exec("\n".join(source.splitlines()[node.lineno - 1 : node.end_lineno]), namespace)
    monkeypatch.setattr(reports, "get_report", namespace["get_report"])
    with client(ctx) as http:
        assert http.get("/api/reports/_ci_smoke/run1/summary.md/x").status_code == 500


def test_preflight_removal_mutations(fixture, monkeypatch):
    root, report, ctx = fixture
    target = report
    target.unlink()
    target.mkdir()
    with client(ctx) as http:
        safe(
            http.post("/api/reports/_ci_smoke", json={"template": "summary", "run_id": "run1"}),
            root,
            409,
        )
        monkeypatch.setattr(
            reports,
            "_preflight_report_destinations",
            lambda root, study, output, filename, charts: root / study / output / filename,
        )
        response = http.post(
            "/api/reports/_ci_smoke", json={"template": "summary", "run_id": "run1"}
        )
        assert response.status_code == 500


def test_bounded_child_failure_is_not_success():
    def failed():
        consumer_ready("deliberate consumer assertion")
        raise AssertionError("critical expected failure")

    with pytest.raises(AssertionError, match="critical expected failure"):
        bounded_call(failed, timeout=2)


@pytest.mark.parametrize("consumer", ["template", "preview", "zip", "chart"])
def test_four_restored_fifo_readers_fail_with_bounded_readiness(fixture, consumer):
    import shutil

    root, report, ctx = fixture
    if consumer == "template":
        shutil.copytree(REPO_ROOT / "report/templates", root / "report/templates")
        target = root / "report/templates/summary.md.j2"
    elif consumer == "preview":
        target = report
    elif consumer == "zip":
        target = root / "results/_ci_smoke/analysis/charts/manifest.json"
    else:
        target = root / "results/_ci_smoke/analysis/summary.json"

    def unsafe_action():
        def swapped_reader(path, **kwargs):
            if path == target:
                path.unlink()
                os.mkfifo(path)
            return path.read_bytes()

        if consumer == "template":
            reports._read_template_bytes = swapped_reader
        elif consumer == "preview":
            reports.read_regular_bytes = swapped_reader
        elif consumer == "zip":
            delivery.read_regular_bytes = swapped_reader
        else:
            analysis.charts.read_regular_bytes = swapped_reader
        with client(ctx) as http:
            if consumer == "template":
                http.post("/api/reports/_ci_smoke", json={"template": "summary", "run_id": "run1"})
            elif consumer == "preview":
                http.get("/api/reports/_ci_smoke/run1/summary.md")
            elif consumer == "zip":
                http.get("/api/analysis/_ci_smoke/charts.zip")
            else:
                http.get("/api/analysis/_ci_smoke/charts/suite_scores.png")

    with pytest.raises(AssertionError, match="deadline exceeded.*HTTP"):
        bounded_call(unsafe_action, timeout=2)


def test_direct_render_all_reserved_inapplicable_destination(fixture):
    import json

    root, _, _ = fixture
    directory = root / "results/_ci_smoke/analysis"
    summary = json.loads((directory / "summary.json").read_bytes())
    path = directory / "charts/speed_1080.png"
    assert not path.exists()
    path.mkdir()
    before = {
        p.relative_to(directory).as_posix(): p.read_bytes()
        for p in directory.rglob("*")
        if p.is_file()
    }
    from analysis._io import ArtifactDestinationError

    with pytest.raises(ArtifactDestinationError, match="speed_1080.png"):
        analysis.charts.render_all(study="_ci_smoke", results_dir=root / "results", summary=summary)
    assert before == {
        p.relative_to(directory).as_posix(): p.read_bytes()
        for p in directory.rglob("*")
        if p.is_file()
    }


def test_missing_and_render_error_restored_mutations(fixture, monkeypatch):
    root, _, ctx = fixture
    summary = root / "results/_ci_smoke/analysis/summary.json"
    data = summary.read_bytes()
    summary.unlink()
    with client(ctx) as http:
        safe(http.get("/api/analysis/_ci_smoke/charts/suite_scores.png"), root, 404)
    # Restore both b139 call boundaries: the raw open error is misreported by the service.
    import ast

    for module, name in ((analysis.charts, "_summary"), (delivery, "get_chart_bytes")):
        relative = Path(module.__file__).relative_to(REPO_ROOT)
        source = subprocess.check_output(
            ["git", "show", f"b139ec9:{relative}"], cwd=REPO_ROOT, text=True
        )
        node = next(
            n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == name
        )
        namespace = dict(module.__dict__)
        exec("\n".join(source.splitlines()[node.lineno - 1 : node.end_lineno]), namespace)
        monkeypatch.setattr(module, name, namespace[name])
    with client(ctx) as http:
        response = http.get("/api/analysis/_ci_smoke/charts/suite_scores.png")
        assert (
            response.status_code == 404 and str(root) in response.text and "Errno" in response.text
        )
        summary.write_bytes(data)
        response = http.get("/api/analysis/_ci_smoke/charts/speed.png")
        assert response.status_code == 409 and "Unsafe or invalid" in response.text


@pytest.mark.parametrize("run", [None, "run1"])
def test_cli_unexpected_failure_scope_and_privacy(fixture, run):
    root, _, _ = fixture
    launch = [
        sys.executable,
        "-I",
        "-c",
        f"import sys;sys.path.insert(0,{str(REPO_ROOT)!r});import analysis;"
        f"assert analysis.__file__.startswith({str(REPO_ROOT)!r});"
        f"analysis.analyze_study=lambda **kw: (_ for _ in ()).throw(OSError({str(root)!r}));"
        "from crucible.cli import main;main()",
        "analyze",
        "--study",
        "_ci_smoke",
        "--force",
    ]
    if run is not None:
        launch += ["--run-id", run]
    result = subprocess.run(launch, cwd=root, capture_output=True, text=True, timeout=30)
    assert result.returncode == 1
    diagnostic = " ".join((result.stdout + result.stderr).split())
    assert str(root) not in diagnostic and "Errno" not in diagnostic
    assert "--study _ci_smoke" in diagnostic and "--force" in diagnostic
    assert ("--run-id run1" in diagnostic) == (run is not None)


@pytest.mark.parametrize("kind", ["file", "fifo", "socket"])
def test_report_parent_entry_refusal(fixture, kind):
    root, report, ctx = fixture
    folder = report.parent
    saved = folder.with_name("run1-saved")
    folder.rename(saved)
    folder.write_bytes(b"occupied")
    if kind != "file":
        install(folder, kind, root / "unused")
    before = snapshot(root)
    with client(ctx) as http:
        response = http.post(
            "/api/reports/_ci_smoke", json={"template": "summary", "run_id": "run1"}
        )
        safe(response, root, 409)
        assert "_ci_smoke/run1" in response.text and "remove or rename" in response.text
    assert snapshot(root) == before
    folder.unlink()
    saved.rename(folder)


def test_analysis_variant_preflight_restored_mutation(fixture, monkeypatch):
    from analysis import _io

    root, _, ctx = fixture
    directory = root / "results/_ci_smoke/analysis"
    path = directory / "charts/format_failures.png"
    path.unlink()
    path.mkdir()
    sentinel = directory / "leaderboard.md"
    sentinel.write_bytes(b"prior")
    with client(ctx) as http:
        safe(http.get("/api/analysis/_ci_smoke?run_id=run1"), root, 409)
        assert sentinel.read_bytes() == b"prior"
        for module in (_io, analysis, analysis.stats, analysis.charts):
            monkeypatch.setattr(module, "preflight_artifact_destinations", lambda *a: None)
        response = http.get("/api/analysis/_ci_smoke?run_id=run1")
        assert response.status_code == 500
        assert sentinel.read_bytes() != b"prior"


def test_study_validation_stage_mutation(fixture, monkeypatch):
    root, _, ctx = fixture
    with client(ctx) as http:
        response = http.get("/api/analysis/unknown/charts/suite_scores.png")
        safe(response, root, 404)
        assert "unknown" not in response.text
        monkeypatch.setattr(delivery, "_known_chart_study", lambda ctx, study: study)
        response = http.get("/api/analysis/unknown/charts/suite_scores.png")
        assert response.status_code == 404 and "unknown" in response.text


def test_report_chart_capture_post_open_identity(fixture, monkeypatch):
    root, report, _ = fixture
    target = next((report.parent / "charts").glob("*.png"))
    original = os.open
    data = target.read_bytes()
    captures = []

    def opening(path, flags, *args, **kwargs):
        fd = original(path, flags, *args, **kwargs)
        if Path(path) == target:
            captures.append(True)
            target.unlink()
            target.write_bytes(b"new name")
        return fd

    monkeypatch.setattr(os, "open", opening)
    reports._write_once(target, data)
    assert captures == [True]


def test_report_selected_destinations_all_templates_scopes(fixture):
    root, _, ctx = fixture
    for run in (None, "run1"):
        delivery.get_analysis(ctx, "_ci_smoke", run_id=run)
        for template in ("summary", "leaderboard", "hypotheses", "limitations", "blog"):
            target = root / "report/_ci_smoke" / (run or "latest") / f"{template}.md"
            target.parent.mkdir(parents=True, exist_ok=True)
            original = target.read_bytes() if target.exists() else None
            target.unlink(missing_ok=True)
            target.mkdir()
            before = snapshot(root)
            with client(ctx) as http:
                response = http.post(
                    "/api/reports/_ci_smoke",
                    json={"template": template, "run_id": run, "ack_wording": True},
                )
                safe(response, root, 409)
                assert "remove or rename" in response.text and target.name in response.text
            assert snapshot(root) == before
            target.rmdir()
            if original is not None:
                target.write_bytes(original)
            with client(ctx) as http:
                assert (
                    http.post(
                        "/api/reports/_ci_smoke",
                        json={"template": template, "run_id": run, "ack_wording": True},
                    ).status_code
                    == 200
                )


def test_escaping_study_results_alias_refused_consistently(fixture):
    root, _, ctx = fixture
    study = root / "results/_ci_smoke"
    outside = root / "outside-study"
    study.rename(outside)
    study.symlink_to(outside)
    with client(ctx) as http:
        for path in (
            "/api/analysis/_ci_smoke?run_id=run1",
            "/api/analysis/_ci_smoke/charts/suite_scores.png",
            "/api/analysis/_ci_smoke/charts.zip",
        ):
            safe(http.get(path), root, 403)
        safe(
            http.post("/api/reports/_ci_smoke", json={"template": "summary", "run_id": "run1"}),
            root,
            403,
        )


def test_report_configured_root_and_study_parent_entries(fixture):
    root, _, ctx = fixture
    for parent in (root / "report", root / "report/_ci_smoke"):
        for kind in ("file", "fifo"):
            saved = parent.with_name(parent.name + "-saved")
            parent.rename(saved)
            parent.write_bytes(b"occupied") if kind == "file" else os.mkfifo(parent)
            before = {
                p.relative_to(saved).as_posix(): p.read_bytes()
                for p in saved.rglob("*")
                if p.is_file()
            }
            with client(ctx) as http:
                response = http.post(
                    "/api/reports/_ci_smoke", json={"template": "summary", "run_id": "run1"}
                )
                safe(response, root, 409)
                assert "remove or rename" in response.text
            assert before == {
                p.relative_to(saved).as_posix(): p.read_bytes()
                for p in saved.rglob("*")
                if p.is_file()
            }
            parent.unlink()
            saved.rename(parent)
