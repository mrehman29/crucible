"""Frozen data contracts and Suite protocol for Crucible."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, field_validator

ErrorType = Literal[
    "timeout",
    "parse_error",
    "api_error",
    "context_overflow",
    "tool_loop_limit",
]

_MODEL_ID_RE = re.compile(r"^[a-z0-9_][a-z0-9._-]*$")
_STUDY_NAME_RE = re.compile(r"^[a-z0-9_-]+$")
_ENV_VAR_RE = re.compile(r"^[A-Z_][A-Z0-9_]*$")
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


class Task(BaseModel):
    """A single evaluation task generated deterministically by a Suite."""

    model_config = ConfigDict(extra="forbid")

    task_id: str
    suite: str
    seed_set: Literal["public", "private"]
    seed: int | str
    bucket: str | int | None = None
    prompt: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


class Completion(BaseModel):
    """Model completion output and telemetry returned by the client."""

    model_config = ConfigDict(extra="forbid")

    text: str
    reasoning: str | None = None
    reasoning_source: Literal["reasoning_content", "think_tags", "none"] = "none"
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    messages: list[dict[str, Any]] = Field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    ttft_s: float = 0.0
    latency_s: float = 0.0
    tok_per_s: float = 0.0
    server_stats: dict[str, Any] | None = None
    error: ErrorType | None = None
    finish_reason: str | None = None
    raw_response: dict[str, Any] | None = None


class Grade(BaseModel):
    """Deterministic grading output for a Task + Completion."""

    model_config = ConfigDict(extra="forbid")

    score: float = Field(ge=0.0, le=1.0)
    passed: bool
    reason: str = ""
    rules: list[dict[str, Any]] = Field(default_factory=list)
    detail: dict[str, Any] = Field(default_factory=dict)


class Result(BaseModel):
    """One JSONL result record (PLAN.md A5.4)."""

    model_config = ConfigDict(extra="forbid")

    study: str
    run_id: str
    suite: str
    task_id: str
    seed_set: Literal["public", "private"]
    seed: int | str
    model_id: str
    model_label: str
    model_tags: dict[str, Any] = Field(default_factory=dict)
    thinking: bool
    sampling: dict[str, Any] = Field(default_factory=dict)
    score: float = Field(ge=0.0, le=1.0)
    passed: bool
    error: ErrorType | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    ttft_s: float = 0.0
    latency_s: float = 0.0
    tok_per_s: float = 0.0
    server_stats: dict[str, Any] | None = None
    output_ref: str
    env: dict[str, Any] = Field(default_factory=dict)
    meta: dict[str, Any] = Field(default_factory=dict)
    content_masked: bool = False


class ArtifactSpec(BaseModel):
    """Model artifact location and integrity metadata."""

    model_config = ConfigDict(extra="forbid")

    format: Literal["gguf", "awq", "gptq", "mlx", "safetensors", "api"]
    hf_repo: str
    hf_file: str
    sha256: str | None = None

    @field_validator("sha256")
    @classmethod
    def _validate_sha256(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return value
        if value.startswith("<") and value.endswith(">"):
            return value
        if not _SHA256_RE.match(value):
            raise ValueError("sha256 must be a 64-char hex digest, empty, or a <placeholder>")
        return value.lower()


class ServingSpec(BaseModel):
    """Backend serving configuration for a model."""

    model_config = ConfigDict(extra="forbid")

    backend: str
    engine: str
    server_model_key: str
    endpoint: str
    api_key_env: str | None = None
    ctx_len: int = Field(gt=0)
    timeout_s: int = Field(default=600, gt=0)

    @field_validator("api_key_env")
    @classmethod
    def _validate_api_key_env(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not _ENV_VAR_RE.match(value):
            raise ValueError(
                "api_key_env must be an environment variable name matching ^[A-Z_][A-Z0-9_]*$"
            )
        return value


class ReasoningSpec(BaseModel):
    """Model-specific thinking toggle and reasoning extraction config."""

    model_config = ConfigDict(extra="forbid")

    supports_thinking: bool
    toggle: str
    on: dict[str, Any] = Field(default_factory=dict)
    off: dict[str, Any] = Field(default_factory=dict)
    output: Literal["auto", "reasoning_content", "think_tags", "none"] = "auto"


class SamplingParams(BaseModel):
    """Explicit sampling parameters sent on every completion request."""

    model_config = ConfigDict(extra="forbid")

    temperature: float = Field(ge=0.0, le=2.0)
    top_p: float = Field(ge=0.0, le=1.0)
    top_k: int = Field(ge=0)
    min_p: float = Field(ge=0.0, le=1.0)
    max_tokens: int | None = Field(default=None, gt=0)


class SamplingSpec(BaseModel):
    """Sampling defaults and optional thinking-off override."""

    model_config = ConfigDict(extra="forbid")

    default: SamplingParams
    thinking_off: SamplingParams | None = None


class ModelSpec(BaseModel):
    """Complete model specification (PLAN.md A5.1)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    display_name: str
    tags: dict[str, str | int | float | bool] = Field(default_factory=dict)
    artifact: ArtifactSpec
    serving: ServingSpec
    reasoning: ReasoningSpec
    sampling: SamplingSpec
    license: str

    @field_validator("id")
    @classmethod
    def _validate_id(cls, value: str) -> str:
        if not _MODEL_ID_RE.match(value):
            raise ValueError("id must match ^[a-z0-9_][a-z0-9._-]*$")
        return value


class SeedsSpec(BaseModel):
    """Public and private seed configuration."""

    model_config = ConfigDict(extra="forbid")

    public: list[int] = Field(default_factory=list)
    private_env: str | None = None

    @field_validator("private_env")
    @classmethod
    def _validate_private_env(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not _ENV_VAR_RE.match(value):
            raise ValueError(
                "private_env must be an environment variable name matching ^[A-Z_][A-Z0-9_]*$"
            )
        return value


class ComparisonSpec(BaseModel):
    """Pairwise comparison definition in a study."""

    model_config = ConfigDict(extra="forbid")

    id: str
    a: str
    b: str
    question: str


class HypothesisCheckSpec(BaseModel):
    """Automated hypothesis check rule."""

    model_config = ConfigDict(extra="forbid")

    metric: str
    compare: list[str] = Field(min_length=2, max_length=2)
    expect: str


class HypothesisSpec(BaseModel):
    """Up-front study hypothesis."""

    model_config = ConfigDict(extra="forbid")

    id: str
    text: str
    check: HypothesisCheckSpec | None = None


class FairnessSpec(BaseModel):
    """Fairness constraints for study comparisons."""

    model_config = ConfigDict(extra="forbid")

    same_engine_required: bool = True


class StudySpec(BaseModel):
    """Complete study specification (PLAN.md A5.2)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    title: str
    models: dict[str, str]
    thinking_modes: list[Literal["on", "off"]]
    suites: list[str]
    suite_options: dict[str, dict[str, Any]] = Field(default_factory=dict)
    seeds: SeedsSpec
    score_weights: Literal["default"] | dict[str, float] = "default"
    comparisons: list[ComparisonSpec] = Field(default_factory=list)
    hypotheses: list[HypothesisSpec] = Field(default_factory=list)
    fairness: FairnessSpec = Field(default_factory=FairnessSpec)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        if not _STUDY_NAME_RE.match(value):
            raise ValueError("name must match ^[a-z0-9_-]+$")
        return value


@runtime_checkable
class Suite(Protocol):
    """Suite protocol with an optional ``tool_executor`` extension hook.

    Suites that implement ``tool_executor(task)`` may also return ``max_turns``
    from ``build_messages``; the runner detects that extension with ``getattr``.
    """

    name: str

    def generate(self, seed: int, n: int, options: dict[str, Any]) -> list[Task]:
        """Generate `n` deterministic tasks for `seed`."""
        ...

    def build_messages(self, task: Task) -> dict[str, Any]:
        """Return chat fields; optionally include `max_turns` for tool loops."""
        ...

    def grade(self, task: Task, completion: Completion) -> Grade:
        """Grade `completion` for `task`, returning a score in [0.0, 1.0]."""
        ...


@runtime_checkable
class ToolSuite(Protocol):
    """Optional multi-turn suite extension kept separate for runtime compatibility."""

    def tool_executor(self, task: Task) -> Callable[[str, dict[str, Any]], str] | None:
        """Return a local tool executor, or ``None`` for a non-tool task."""
        ...


def export_schemas() -> dict[str, dict[str, Any]]:
    """Export JSON Schemas for all frozen Crucible contracts."""
    models: dict[str, type[BaseModel]] = {
        "Task": Task,
        "Completion": Completion,
        "Grade": Grade,
        "Result": Result,
        "ModelSpec": ModelSpec,
        "StudySpec": StudySpec,
    }
    return {name: model.model_json_schema() for name, model in models.items()}
