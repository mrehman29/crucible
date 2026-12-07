"""Model registry and check routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request

from crucible.api.schemas import (
    ErrorResponse,
    ModelCheckResponse,
    ModelDetailResponse,
    ModelListResponse,
    ModelMutationResponse,
)
from crucible.config import ValidationResult
from crucible.service import models as svc_models

router = APIRouter(prefix="/api/models", tags=["models"])


@router.get("", response_model=ModelListResponse)
def list_models(request: Request) -> dict[str, Any]:
    return {"items": svc_models.list_models(request.app.state.ctx)}


@router.post(
    "",
    response_model=ModelMutationResponse | ValidationResult,
    responses={409: {"model": ErrorResponse}, 422: {"model": ValidationResult}},
)
def create_model(
    request: Request,
    payload: dict[str, Any],
    dry_run: bool = Query(default=False),
) -> dict[str, Any]:
    return svc_models.create_model(request.app.state.ctx, payload, dry_run=dry_run)


@router.get(
    "/{model_id}", response_model=ModelDetailResponse, responses={404: {"model": ErrorResponse}}
)
def get_model(request: Request, model_id: str) -> dict[str, Any]:
    return svc_models.get_model(request.app.state.ctx, model_id)


@router.put(
    "/{model_id}",
    response_model=ModelMutationResponse,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ValidationResult},
    },
)
def update_model(
    request: Request,
    model_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return svc_models.update_model(request.app.state.ctx, model_id, payload)


@router.post(
    "/{model_id}/check",
    response_model=ModelCheckResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def check_model(request: Request, model_id: str) -> dict[str, Any]:
    return svc_models.check_model(request.app.state.ctx, model_id)
