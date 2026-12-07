"""Run preflight, lifecycle, and SSE event stream routes."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, field_validator

from crucible.api.schemas import (
    ErrorResponse,
    PreflightResponse,
    RunListResponse,
    RunStateResponse,
    SseEvent,
)
from crucible.runner import validate_run_id
from crucible.service import runs as svc_runs

router = APIRouter(prefix="/api/runs", tags=["runs"])


class RunRequest(BaseModel):
    study: str
    models: list[str] | None = None
    suites: list[str] | None = None
    limit: int | None = None
    seed_set: Literal["public", "private"] = "public"
    run_id: str | None = None

    @field_validator("run_id")
    @classmethod
    def _check_run_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_run_id(value)


class ResumeRequest(BaseModel):
    force: bool = False


@router.post(
    "/preflight",
    response_model=PreflightResponse,
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def preflight(request: Request, body: RunRequest) -> dict[str, Any]:
    return svc_runs.preflight_run(
        request.app.state.ctx,
        study=body.study,
        models=body.models,
        suites=body.suites,
        limit=body.limit,
        seed_set=body.seed_set,
    )


@router.get("", response_model=RunListResponse)
def list_runs(request: Request) -> dict[str, Any]:
    return {"items": svc_runs.list_runs(request.app.state.ctx)}


@router.post(
    "",
    response_model=RunStateResponse,
    responses={
        409: {"model": PreflightResponse | ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
def create_run(request: Request, body: RunRequest) -> dict[str, Any]:
    return svc_runs.create_run(
        request.app.state.ctx,
        request.app.state.worker,
        study=body.study,
        models=body.models,
        suites=body.suites,
        limit=body.limit,
        seed_set=body.seed_set,
        run_id=body.run_id,
    )


@router.get(
    "/{run_id}",
    response_model=RunStateResponse,
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def get_run(request: Request, run_id: str) -> dict[str, Any]:
    return svc_runs.get_run(request.app.state.ctx, run_id)


@router.post(
    "/{run_id}/pause",
    response_model=RunStateResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def pause_run(request: Request, run_id: str) -> dict[str, Any]:
    return svc_runs.pause_run(request.app.state.ctx, request.app.state.worker, run_id)


@router.post(
    "/{run_id}/resume",
    response_model=RunStateResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def resume_run(
    request: Request,
    run_id: str,
    body: ResumeRequest | None = None,
) -> dict[str, Any]:
    force = body.force if body is not None else False
    return svc_runs.resume_run(
        request.app.state.ctx,
        request.app.state.worker,
        run_id,
        force=force,
    )


@router.post(
    "/{run_id}/cancel",
    response_model=RunStateResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def cancel_run(request: Request, run_id: str) -> dict[str, Any]:
    return svc_runs.cancel_run(request.app.state.ctx, request.app.state.worker, run_id)


@router.post(
    "/{run_id}/operator/{prompt_id}/continue",
    response_model=RunStateResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def continue_operator(request: Request, run_id: str, prompt_id: str) -> dict[str, Any]:
    return svc_runs.continue_operator(
        request.app.state.ctx,
        request.app.state.worker,
        run_id,
        prompt_id,
    )


@router.get(
    "/{run_id}/events",
    response_class=StreamingResponse,
    responses={
        404: {"model": ErrorResponse},
        200: {
            "model": SseEvent,
            "content": {"text/event-stream": {"schema": {"$ref": "#/components/schemas/SseEvent"}}},
        },
    },
)
async def stream_events(
    request: Request,
    run_id: str,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    follow: bool = Query(default=True),
) -> StreamingResponse:
    ctx = request.app.state.ctx
    after_id = int(last_event_id) if (last_event_id and last_event_id.isdigit()) else 0

    # Validate run exists up front so 404 is returned cleanly
    svc_runs.get_run(ctx, run_id)

    async def _gen() -> Any:
        cursor = after_id
        final_drains = 0
        while True:
            events = await asyncio.to_thread(svc_runs.get_run_events, ctx, run_id, cursor)
            for ev in events:
                cursor = int(ev["id"])
                yield (f"id: {cursor}\nevent: {ev['event']}\ndata: {json.dumps(ev['data'])}\n\n")
            if not follow:
                break
            state = await asyncio.to_thread(svc_runs.get_run, ctx, run_id)
            terminal_status = state.get("status") in {
                "done",
                "failed",
                "cancelled",
                "paused",
                "interrupted",
            }
            current_state_event = any(
                ev["event"] == "state" and ev["data"].get("status") == state.get("status")
                for ev in events
            )
            if terminal_status and current_state_event:
                break
            if terminal_status:
                final_drains += 1
                if final_drains >= 2:
                    break
            else:
                final_drains = 0
            yield ": keepalive\n\n"
            await asyncio.sleep(0.1)

    return StreamingResponse(_gen(), media_type="text/event-stream")
