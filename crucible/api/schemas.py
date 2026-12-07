"""Typed Pydantic response schemas for Crucible Service API (OpenAPI contract)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from crucible.config import ValidationResult
from crucible.schema import ModelSpec, Result, StudySpec


class HealthResponse(BaseModel):
    status: str
    version: str
    started_at: str


class HostStatus(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    endpoint: str
    backend: str
    remote: bool
    api_key_env: str | None = None
    models: list[str] = Field(default_factory=list)
    status: str
    latency_ms: float | None = None
    engine_history: list[str] = Field(default_factory=list)


class EnvVarStatus(BaseModel):
    name: str
    is_set: bool
    used_by: list[str] = Field(default_factory=list)
    count: int | None = None


class GpuLockStatus(BaseModel):
    configured: bool
    locked: bool


class EnvStatusResponse(BaseModel):
    hosts: list[HostStatus] = Field(default_factory=list)
    env_vars: list[EnvVarStatus] = Field(default_factory=list)
    gpu_lock: GpuLockStatus


class CheckItem(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    status: str
    detail: str
    state: str | None = None


class ModelCheckResponse(BaseModel):
    model_id: str
    checked_at: str
    passed: bool
    checks: list[CheckItem] = Field(default_factory=list)


class ModelSummary(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    display_name: str
    last_check: ModelCheckResponse | None = None
    reachable: bool | None = None
    used_in: list[str] = Field(default_factory=list)


class ModelListResponse(BaseModel):
    items: list[ModelSummary] = Field(default_factory=list)


class ModelDetailResponse(BaseModel):
    model: ModelSpec
    yaml: str
    used_in: list[str] = Field(default_factory=list)
    last_check: ModelCheckResponse | None = None


class ModelMutationResponse(BaseModel):
    model: ModelSpec
    validation: ValidationResult


class StudyListResponse(BaseModel):
    items: list[StudySpec | dict[str, Any]] = Field(default_factory=list)


class StudyDetailResponse(BaseModel):
    study: StudySpec | dict[str, Any]
    yaml: str
    validation: ValidationResult


class RunEstimate(BaseModel):
    tasks_total: int
    estimated_minutes: float


class PreflightResponse(BaseModel):
    ok: bool
    checked_at: str
    checks: list[CheckItem] = Field(default_factory=list)
    operator_steps: list[str] = Field(default_factory=list)
    estimate: RunEstimate


class RunStateResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    study: str
    run_id: str
    status: Literal[
        "queued",
        "preflight",
        "running",
        "paused",
        "waiting_operator",
        "interrupted",
        "done",
        "cancelled",
        "failed",
    ]
    sub_state: Literal["waiting_operator"] | None = None
    prompt: dict[str, Any] | None = None
    seed_set: str = "public"
    tasks_done: int = 0
    tasks_total: int = 0
    elapsed_s: float = 0.0
    eta_s: float | None = None
    tasks_per_hour: float = 0.0
    live: bool = False
    progress: dict[str, Any] = Field(default_factory=dict)
    errors: dict[str, int] = Field(default_factory=dict)
    skipped_modes: list[dict[str, str]] = Field(default_factory=list)
    current_task: dict[str, Any] | None = None
    updated_at: str = ""


class RunListResponse(BaseModel):
    items: list[RunStateResponse] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    """Typed service error; detail may contain a preflight report."""

    detail: Any


class MaskedOutputResponse(BaseModel):
    masked: Literal[True] = True


class SseEvent(BaseModel):
    id: int
    event: Literal[
        "progress",
        "current_task",
        "task_result",
        "operator_prompt",
        "host_check",
        "state",
        "warning",
        "error",
    ]
    data: dict[str, Any]
    ts: str


class ResultsPageResponse(BaseModel):
    items: list[Result] = Field(default_factory=list)
    total: int
    next_cursor: int | None = None


class OutputDocResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    task_id: str
    suite: str
    model_id: str
    thinking: bool
    seed_set: str
    seed: int | str
    messages: list[dict[str, Any]] = Field(default_factory=list)
    reasoning: str | None = None
    reasoning_source: str = "none"
    final_answer: str = ""
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    grade: dict[str, Any] = Field(default_factory=dict)
    detail: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class AnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    study: str
    run_id: str | None = None
    stub: bool = True
    total_results: int = 0
    models: dict[str, Any] = Field(default_factory=dict)
    modes: list[bool] = Field(default_factory=list)
    comparisons: list[dict[str, Any]] = Field(default_factory=list)
    hypotheses: list[dict[str, Any]] = Field(default_factory=list)
    thinking_effect: dict[str, Any] = Field(default_factory=dict)
    errors: dict[str, int] = Field(default_factory=dict)
    efficiency: dict[str, Any] = Field(default_factory=dict)
    charts: list[str] = Field(default_factory=list)


class ReportTemplateItem(BaseModel):
    id: str
    name: str
    filename: str


class TemplatesListResponse(BaseModel):
    items: list[ReportTemplateItem] = Field(default_factory=list)


class ReportFactCheckRow(BaseModel):
    claim: str
    source: str
    value: Any
    status: str


class ReportResponse(BaseModel):
    study: str
    run_id: str
    file: str
    path: str
    fact_check: list[ReportFactCheckRow] = Field(default_factory=list)
    content: str
