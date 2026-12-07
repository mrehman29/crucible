"""Report template and generation routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from crucible.api.schemas import ErrorResponse, ReportResponse, TemplatesListResponse
from crucible.service import reports as svc_reports

router = APIRouter(prefix="/api/reports", tags=["reports"])


class GenerateReportRequest(BaseModel):
    template: str = "summary"
    run_id: str | None = None
    ack_wording: bool = False


@router.get("/templates", response_model=TemplatesListResponse)
def list_templates() -> dict[str, Any]:
    return {"items": svc_reports.list_templates()}


@router.post(
    "/{study}",
    response_model=ReportResponse,
    responses={
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
def generate_report(
    request: Request,
    study: str,
    body: GenerateReportRequest | None = None,
) -> dict[str, Any]:
    req = body or GenerateReportRequest()
    return svc_reports.generate_report(
        request.app.state.ctx,
        study,
        template=req.template,
        run_id=req.run_id,
        ack_wording=req.ack_wording,
    )


@router.get(
    "/{study}/{file:path}", responses={403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}}
)
def get_report(request: Request, study: str, file: str) -> PlainTextResponse:
    content = svc_reports.get_report(request.app.state.ctx, study, file)
    return PlainTextResponse(content=content, media_type="text/markdown")
