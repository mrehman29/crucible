"""Analysis service hooks with deterministic WP1 summary stub fallback."""

from __future__ import annotations

import io
import zipfile
from typing import Any

from crucible.config import load_study_spec
from crucible.registry import get_chart, list_charts
from crucible.service import ServiceContext, ServiceError
from crucible.service.results import query_results
from crucible.service.studies import _resolve_study_dir


def get_analysis(
    ctx: ServiceContext,
    study: str,
    *,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Compute study analysis (delegates to WP4 `analysis` if installed, else WP1 stub)."""
    try:
        import analysis as wp4_analysis  # type: ignore[import-not-found]

        if hasattr(wp4_analysis, "analyze_study"):
            return dict(
                wp4_analysis.analyze_study(
                    study=study,
                    run_id=run_id,
                    results_dir=ctx.resolved_results_dir(),
                    studies_dir=ctx.resolved_studies_dir(),
                    models_dir=ctx.resolved_models_dir(),
                )
            )
    except ImportError:
        pass

    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
    if not (study_dir / "study.yaml").exists():
        raise ServiceError(f"Study {study!r} not found", status_code=404)

    spec = load_study_spec(
        study_dir,
        models_dir=ctx.resolved_models_dir(),
        strict_suites=False,
    )
    rows: list[dict[str, Any]] = []
    cursor = 0
    while True:
        res_data = query_results(ctx, study=study, run_id=run_id, cursor=cursor, limit=1000)
        rows.extend(res_data["items"])
        if res_data["next_cursor"] is None:
            break
        cursor = int(res_data["next_cursor"])

    by_model: dict[str, list[dict[str, Any]]] = {}
    errors: dict[str, int] = {}
    for row in rows:
        by_model.setdefault(str(row["model_label"]), []).append(row)
        if row.get("error"):
            err = str(row["error"])
            errors[err] = errors.get(err, 0) + 1

    models_summary: dict[str, Any] = {}
    for label, model_rows in by_model.items():
        scores = [float(r["score"]) for r in model_rows]
        tok_rates = [float(r["tok_per_s"]) for r in model_rows if float(r["tok_per_s"]) > 0]
        ttfts = [float(r["ttft_s"]) for r in model_rows if float(r["ttft_s"]) >= 0]
        passed_cnt = sum(1 for r in model_rows if r["passed"])
        models_summary[label] = {
            "model_id": model_rows[0]["model_id"],
            "n_tasks": len(model_rows),
            "crucible_score": round(100.0 * sum(scores) / len(scores), 2) if scores else 0.0,
            "pass_rate": round(100.0 * passed_cnt / len(model_rows), 2),
            "mean_tok_per_s": round(sum(tok_rates) / len(tok_rates), 2) if tok_rates else 0.0,
            "mean_ttft_s": round(sum(ttfts) / len(ttfts), 4) if ttfts else 0.0,
        }

    comparisons = [
        {
            "id": comp.id,
            "a": comp.a,
            "b": comp.b,
            "question": comp.question,
            "diff": round(
                models_summary.get(comp.a, {}).get("crucible_score", 0.0)
                - models_summary.get(comp.b, {}).get("crucible_score", 0.0),
                2,
            ),
            "verdict": "stub_summary",
        }
        for comp in spec.comparisons
    ]

    hypotheses: list[dict[str, Any]] = [
        {
            "id": hyp.id,
            "text": hyp.text,
            "verdict": "inconclusive" if not rows else "text_only",
            "evidence": {},
        }
        for hyp in spec.hypotheses
    ]

    return {
        "study": study,
        "run_id": run_id,
        "stub": True,
        "total_results": len(rows),
        "models": models_summary,
        "modes": sorted({bool(r["thinking"]) for r in rows}),
        "comparisons": comparisons,
        "hypotheses": hypotheses,
        "thinking_effect": {},
        "errors": errors,
        "efficiency": {
            lbl: {
                "mean_tok_per_s": info["mean_tok_per_s"],
                "mean_ttft_s": info["mean_ttft_s"],
            }
            for lbl, info in models_summary.items()
        },
        "charts": list_charts(),
    }


def get_chart_bytes(
    ctx: ServiceContext,
    study: str,
    chart_id: str,
    ext: str,
) -> tuple[bytes, str]:
    """Render a registered chart or return 404 if not registered."""
    if ext not in {"png", "svg"}:
        raise ServiceError("Unsupported chart extension; use png or svg", status_code=400)
    try:
        renderer = get_chart(chart_id)
    except KeyError as exc:
        raise ServiceError(str(exc), status_code=404) from exc
    data = renderer(study=study, ext=ext, results_dir=ctx.resolved_results_dir())
    media = "image/svg+xml" if ext == "svg" else "image/png"
    return bytes(data), media


def get_charts_zip(ctx: ServiceContext, study: str) -> bytes:
    """Bundle available charts for `study` into a ZIP archive."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for chart_id in list_charts():
            try:
                data, _ = get_chart_bytes(ctx, study, chart_id, "svg")
                zf.writestr(f"{chart_id}.svg", data)
            except Exception:
                continue
    return buf.getvalue()
