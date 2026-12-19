"""Analysis service integration and deterministic chart delivery."""

from __future__ import annotations

import fcntl
import io
import json
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from crucible.registry import get_chart
from crucible.security import (
    PathContainmentError,
    read_regular_bytes,
    regular_input_path,
    resolve_contained_path,
)
from crucible.service import ServiceContext, ServiceError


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
    """Exclusive lock for publishing reports of one study.

    Report writers hold the analysis lock shared (so they never see a half-written
    analysis), which lets two of them run at once; this second, separate lock serializes
    the chart, report and ``fact_check.md`` read-update-write so no section is lost. It is
    always taken after the shared analysis lock and never by the analyzer, so the two
    cannot deadlock.
    """
    try:
        lock = resolve_contained_path(ctx.resolved_results_dir(), f"{study}/analysis/.publish.lock")
    except PathContainmentError as exc:
        raise ServiceError("Invalid study path", status_code=403) from exc
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a+") as handle:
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
    try:
        from analysis import analyze_study
        from analysis._io import ArtifactDestinationError
        from analysis.load import AnalysisError, StudyNotFoundError

        from crucible.service.studies import _resolve_study_dir

        study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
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
    except PathContainmentError as exc:
        raise ServiceError("Invalid study path", status_code=403) from exc
    except ArtifactDestinationError as exc:
        raise ServiceError(str(exc), status_code=409) from exc
    except AnalysisError as exc:
        # Typed, not text-matched: only a missing study is 404; an existing study whose
        # diagnostics say "not found" (for example a missing model file) is a 422.
        status = 404 if isinstance(exc, StudyNotFoundError) else 422
        raise ServiceError(str(exc), status_code=status) from exc
    except (OSError, ValueError, KeyError) as exc:
        raise ServiceError(f"Analysis failed: {exc}", status_code=500) from exc


def get_chart_bytes(ctx: ServiceContext, study: str, chart_id: str, ext: str) -> tuple[bytes, str]:
    """Render a registered chart with the full service context."""
    if ext not in {"png", "svg"}:
        raise ServiceError("Unsupported chart extension; use png or svg", status_code=400)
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
    except FileNotFoundError as exc:
        raise ServiceError(str(exc), status_code=404) from exc
    except PathContainmentError as exc:
        raise ServiceError("Invalid study path", status_code=403) from exc
    except (OSError, ValueError, RecursionError) as exc:
        raise ServiceError(
            "Unsafe or invalid analysis summary; run analyze --force", status_code=409
        ) from exc
    except Exception as exc:
        raise ServiceError(
            f"Chart {chart_id!r} failed for study {study!r}", status_code=500
        ) from exc
    media = "image/svg+xml" if ext == "svg" else "image/png"
    return bytes(data), media


def get_charts_zip(ctx: ServiceContext, study: str) -> bytes:
    """Bundle persisted chart variants and a stable manifest into a ZIP."""
    try:
        chart_dir = resolve_contained_path(ctx.resolved_results_dir(), f"{study}/analysis/charts")
    except PathContainmentError as exc:
        raise ServiceError("Invalid study path", status_code=403) from exc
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
                allowed = {
                    f"{item['id']}{suffix}"
                    for item in loaded.get("charts", [])
                    if item.get("status") == "ok"
                    for suffix in (".png", ".svg", "_1080.png")
                }
            except (ValueError, RecursionError, TypeError, KeyError, AttributeError) as exc:
                raise ServiceError("Invalid chart manifest", status_code=409) from exc
        files = sorted(
            path
            for path in chart_dir.iterdir()
            if path.name != "manifest.json" and (allowed is None or path.name in allowed)
        )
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
