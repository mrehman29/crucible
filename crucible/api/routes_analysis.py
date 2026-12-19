"""Analysis and chart export routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response

from crucible.api.schemas import AnalysisResponse, ErrorResponse
from crucible.service import analysis as svc_analysis

router = APIRouter(prefix="/api/analysis", tags=["analysis"])


@router.get(
    "/{study}",
    response_model=AnalysisResponse,
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def get_analysis(
    request: Request,
    study: str,
    run_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return svc_analysis.get_analysis(request.app.state.ctx, study, run_id=run_id)


@router.get(
    "/{study}/charts/{chart_id}.{ext}",
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def get_chart(request: Request, study: str, chart_id: str, ext: str) -> Response:
    data, media_type = svc_analysis.get_chart_bytes(request.app.state.ctx, study, chart_id, ext)
    return Response(content=data, media_type=media_type)


@router.get(
    "/{study}/charts.zip", responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}
)
def get_charts_zip(request: Request, study: str) -> Response:
    canonical_study = svc_analysis._known_chart_study(request.app.state.ctx, study)
    data = svc_analysis.get_charts_zip(request.app.state.ctx, study)
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{canonical_study}-charts.zip"'},
    )
