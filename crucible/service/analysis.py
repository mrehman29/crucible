"""Analysis service integration and deterministic chart delivery."""

from __future__ import annotations

import fcntl
import io
import json
import os
import stat
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from crucible.registry import get_chart
from crucible.security import (
    PathContainmentError,
    analysis_recovery_command,
    first_occupying_entry,
    occupancy_recovery,
    read_regular_bytes,
    regular_input_path,
    resolve_contained_path,
)
from crucible.service import ServiceContext, ServiceError


def _known_chart_study(ctx: ServiceContext, study: str) -> str:
    from .studies import _resolve_study_dir

    if "/" in study or study in {".", ".."}:
        raise ServiceError("Invalid study path", status_code=403)
    try:
        directory = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
        if not (directory / "study.yaml").is_file():
            raise ServiceError("Study not found", status_code=404)
    except ServiceError as exc:
        raise ServiceError(
            "Study not found" if exc.status_code == 404 else "Invalid study path",
            status_code=exc.status_code,
        ) from exc
    except (OSError, RuntimeError) as exc:
        raise ServiceError("Invalid study path", status_code=403) from exc
    return directory.name


@contextmanager
def analysis_lock(ctx: ServiceContext, study: str, *, exclusive: bool) -> Iterator[None]:
    try:
        lock = resolve_contained_path(ctx.resolved_results_dir(), f"{study}/analysis/.lock")
    except PathContainmentError as exc:
        raise ServiceError("Invalid study path", status_code=403) from exc
    if not exclusive and not lock.parent.is_dir():
        yield
        return
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a+") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def publication_lock(ctx: ServiceContext, study: str) -> Iterator[None]:
    """Serialize reports with a lock distinct from the analysis lock."""
    try:
        lock = resolve_contained_path(ctx.resolved_results_dir(), f"{study}/analysis/.publish.lock")
        lock.parent.mkdir(parents=True, exist_ok=True)
        try:
            lock_info = lock.lstat()
        except FileNotFoundError:
            lock_info = None
        if lock_info is not None and stat.S_ISLNK(lock_info.st_mode):
            raise ServiceError("Invalid publication lock", status_code=403)
        fd = os.open(lock, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except (PathContainmentError, RuntimeError, OSError) as exc:
        raise ServiceError("Invalid publication lock", status_code=403) from exc
    with os.fdopen(fd, "a+") as handle:
        analysis_lock_path = lock.parent / ".lock"
        if analysis_lock_path.exists():
            published = os.fstat(handle.fileno())
            analysis = analysis_lock_path.stat()
            if (published.st_dev, published.st_ino) == (analysis.st_dev, analysis.st_ino):
                raise ServiceError("Invalid publication lock", status_code=403)
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def get_analysis(
    ctx: ServiceContext,
    study: str,
    *,
    run_id: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Run or load the generic WP4 analysis for a study."""
    command = None
    try:
        from analysis import analyze_study
        from analysis._io import ArtifactDestinationError, preflight_artifact_destinations
        from analysis.load import AnalysisError, StudyNotFoundError

        from crucible.runner import validate_run_id
        from crucible.service.studies import _resolve_study_dir

        study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
        if run_id is not None:
            try:
                run_id = validate_run_id(run_id)
            except ValueError as exc:
                raise ServiceError("Invalid run id", status_code=422) from exc
        command = analysis_recovery_command(study_dir.name, run_id)
        directory = resolve_contained_path(ctx.resolved_results_dir(), f"{study_dir.name}/analysis")
        preflight_artifact_destinations(
            directory, study_dir.name, run_id, results_dir=ctx.resolved_results_dir()
        )
        with analysis_lock(ctx, study_dir.name, exclusive=True):
            return dict(
                analyze_study(
                    study=study,
                    run_id=run_id,
                    results_dir=ctx.resolved_results_dir(),
                    studies_dir=ctx.resolved_studies_dir(),
                    models_dir=ctx.resolved_models_dir(),
                    force=force,
                )
            )
    except ServiceError:
        raise
    except PathContainmentError as exc:
        raise ServiceError("Invalid study path", status_code=403) from exc
    except ArtifactDestinationError as exc:
        raise ServiceError(str(exc), status_code=409) from exc
    except AnalysisError as exc:
        # Typed, not text-matched: only a missing study is 404; an existing study whose
        # diagnostics say "not found" (for example a missing model file) is a 422.
        status = 404 if isinstance(exc, StudyNotFoundError) else 422
        raise ServiceError(str(exc), status_code=status) from exc
    except Exception as exc:
        recovery = f"; re-run `{command}`" if command is not None else ""
        raise ServiceError(f"Analysis failed unexpectedly{recovery}", status_code=500) from exc


def get_chart_bytes(ctx: ServiceContext, study: str, chart_id: str, ext: str) -> tuple[bytes, str]:
    """Render a registered chart with the full service context."""
    if ext not in {"png", "svg"}:
        raise ServiceError("Unsupported chart extension; use png or svg", status_code=400)
    study = _known_chart_study(ctx, study)
    from analysis.charts import ChartNotApplicableError, SummaryCaptureError

    try:
        renderer = get_chart(chart_id)
    except KeyError as exc:
        raise ServiceError(str(exc), status_code=404) from exc
    try:
        data = renderer(
            study=study,
            ext=ext,
            results_dir=ctx.resolved_results_dir(),
            studies_dir=ctx.resolved_studies_dir(),
            models_dir=ctx.resolved_models_dir(),
        )
    except SummaryCaptureError as exc:
        if exc.occupying_entry is not None:
            raise ServiceError(
                occupancy_recovery(exc.occupying_entry, analysis_recovery_command(study)),
                status_code=409,
            ) from exc
        raise ServiceError(
            f"Analysis summary is unavailable or invalid; re-run "
            f"`{analysis_recovery_command(study)}`",
            status_code=exc.status_code,
        ) from exc
    except ChartNotApplicableError as exc:
        raise ServiceError("Chart is not applicable to this analysis", status_code=422) from exc
    except PathContainmentError as exc:
        raise ServiceError("Invalid study path", status_code=403) from exc
    except Exception as exc:
        raise ServiceError(
            f"Chart {chart_id!r} failed for study {study!r}", status_code=500
        ) from exc
    media = "image/svg+xml" if ext == "svg" else "image/png"
    return bytes(data), media


def get_charts_zip(ctx: ServiceContext, study: str) -> bytes:
    """Bundle persisted chart variants and a stable manifest into a ZIP."""
    study = _known_chart_study(ctx, study)
    try:
        return _get_charts_zip(ctx, study)
    except OSError as exc:
        raise ServiceError("Analysis chart inputs are unavailable", status_code=409) from exc


def _get_charts_zip(ctx: ServiceContext, study: str) -> bytes:
    try:
        chart_dir = resolve_contained_path(ctx.resolved_results_dir(), f"{study}/analysis/charts")
        occupying = first_occupying_entry(
            ctx.resolved_results_dir(), f"{study}/analysis/charts", directory=True
        )
        if occupying is not None:
            raise ServiceError(
                occupancy_recovery(occupying, analysis_recovery_command(study)), status_code=409
            )
    except PathContainmentError as exc:
        raise ServiceError("Invalid study path", status_code=403) from exc
    except OSError as exc:
        raise ServiceError("Analysis chart directory is unavailable", status_code=409) from exc
    with analysis_lock(ctx, study, exclusive=False):
        if not chart_dir.is_dir():
            raise ServiceError(
                "Analysis charts are not available; run analyze first", status_code=404
            )
        allowed = None
        try:
            manifest_bytes = read_regular_bytes(regular_input_path(chart_dir, "manifest.json"))
        except FileNotFoundError:
            manifest_bytes = None
        except (OSError, ValueError) as exc:
            raise ServiceError("Unsafe chart manifest", status_code=409) from exc
        if manifest_bytes is not None:
            try:
                from .report_evidence import require_plain_json

                loaded = json.loads(manifest_bytes.decode("utf-8"))
                require_plain_json(loaded)
                for item in loaded.get("charts", []):
                    identifier = item["id"]
                    if (
                        not isinstance(identifier, str)
                        or not identifier
                        or any(part in identifier for part in ("/", "\\", "\0"))
                        or identifier in {".", ".."}
                    ):
                        raise ValueError("Invalid chart identity")
                allowed = {
                    f"{item['id']}{suffix}"
                    for item in loaded.get("charts", [])
                    if item.get("status") == "ok"
                    for suffix in (".png", ".svg", "_1080.png")
                }
            except (ValueError, RecursionError, TypeError, KeyError, AttributeError) as exc:
                raise ServiceError("Invalid chart manifest", status_code=409) from exc
        try:
            if allowed is None:
                files = sorted(
                    path
                    for path in chart_dir.iterdir()
                    if path.name != "manifest.json" and stat.S_ISREG(path.lstat().st_mode)
                )
            else:
                files = [chart_dir / name for name in sorted(allowed)]
        except OSError as exc:
            raise ServiceError("Analysis chart files are unavailable", status_code=409) from exc
        if not files:
            raise ServiceError("Analysis produced no chart files", status_code=500)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                info = zipfile.ZipInfo(path.name)
                info.date_time = (1980, 1, 1, 0, 0, 0)
                info.compress_type = zipfile.ZIP_DEFLATED
                try:
                    data = read_regular_bytes(regular_input_path(chart_dir, path.name))
                except (OSError, ValueError) as exc:
                    raise ServiceError("Unsafe chart file", status_code=409) from exc
                archive.writestr(info, data)
            if manifest_bytes is not None:
                info = zipfile.ZipInfo("manifest.json")
                info.date_time = (1980, 1, 1, 0, 0, 0)
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, manifest_bytes)
        return buf.getvalue()
