"""Health and environment routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from crucible import __version__ as crucible_version
from crucible.api.schemas import EnvStatusResponse, HealthResponse
from crucible.service.env import get_env_status

router = APIRouter(prefix="/api", tags=["env"])


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> dict[str, Any]:
    ctx = request.app.state.ctx
    return {
        "status": "ok",
        "version": crucible_version,
        "started_at": ctx.started_at,
    }


@router.get("/env", response_model=EnvStatusResponse)
def env_status(request: Request) -> dict[str, Any]:
    return get_env_status(request.app.state.ctx, probe=False)


@router.post("/env/check", response_model=EnvStatusResponse)
def env_check(request: Request) -> dict[str, Any]:
    return get_env_status(request.app.state.ctx, probe=True)
