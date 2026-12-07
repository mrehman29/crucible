"""Results query and output inspection routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request

from crucible.api.schemas import (
    ErrorResponse,
    MaskedOutputResponse,
    OutputDocResponse,
    ResultsPageResponse,
)
from crucible.service import results as svc_results

router = APIRouter(prefix="/api", tags=["results"])


@router.get(
    "/results", response_model=ResultsPageResponse, responses={422: {"model": ErrorResponse}}
)
def query_results(
    request: Request,
    study: str | None = Query(default=None),
    run_id: str | None = Query(default=None),
    suite: str | None = Query(default=None),
    model: str | None = Query(default=None),
    thinking: bool | None = Query(default=None),
    seed_set: str | None = Query(default=None),
    passed: bool | None = Query(default=None),
    error: str | None = Query(default=None),
    bucket: str | None = Query(default=None),
    cursor: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=1000),
) -> dict[str, Any]:
    tag_filters: dict[str, str] = {}
    for k, v in request.query_params.items():
        if k.startswith("tag."):
            tag_filters[k[4:]] = v
    return svc_results.query_results(
        request.app.state.ctx,
        study=study,
        run_id=run_id,
        suite=suite,
        model=model,
        thinking=thinking,
        seed_set=seed_set,
        tag_filters=tag_filters or None,
        passed=passed,
        error=error,
        bucket=bucket,
        cursor=cursor,
        limit=limit,
    )


@router.get(
    "/outputs/{ref:path}",
    response_model=OutputDocResponse,
    responses={403: {"model": MaskedOutputResponse}, 404: {"model": ErrorResponse}},
)
def get_output(request: Request, ref: str) -> dict[str, Any]:
    return svc_results.get_output(request.app.state.ctx, ref)
