"""Study management and validation routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from crucible.api.schemas import ErrorResponse, StudyDetailResponse, StudyListResponse
from crucible.config import ValidationResult
from crucible.service import studies as svc_studies

router = APIRouter(prefix="/api/studies", tags=["studies"])


class CreateStudyRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str
    from_study: str = Field(default="_template", alias="from")


@router.get("", response_model=StudyListResponse)
def list_studies(request: Request) -> dict[str, Any]:
    return {"items": svc_studies.list_studies(request.app.state.ctx)}


@router.post(
    "",
    response_model=StudyDetailResponse,
    responses={409: {"model": ErrorResponse}, 422: {"model": ValidationResult}},
)
def create_study(request: Request, body: CreateStudyRequest) -> dict[str, Any]:
    return svc_studies.create_study(
        request.app.state.ctx,
        body.name,
        from_study=body.from_study,
    )


@router.get(
    "/{name}", response_model=StudyDetailResponse, responses={404: {"model": ErrorResponse}}
)
def get_study(request: Request, name: str) -> dict[str, Any]:
    return svc_studies.get_study(request.app.state.ctx, name)


@router.put(
    "/{name}",
    response_model=StudyDetailResponse,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ValidationResult},
    },
)
def update_study(request: Request, name: str, payload: dict[str, Any]) -> dict[str, Any]:
    return svc_studies.update_study(request.app.state.ctx, name, payload)


@router.post(
    "/{name}/validate",
    response_model=ValidationResult,
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def validate_study(request: Request, name: str) -> dict[str, Any]:
    return svc_studies.validate_study(request.app.state.ctx, name)
