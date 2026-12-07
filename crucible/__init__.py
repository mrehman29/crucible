"""Crucible: reproducible, contamination-resistant evaluation harness for local LLMs."""

from crucible.schema import (
    ArtifactSpec,
    ComparisonSpec,
    Completion,
    ErrorType,
    FairnessSpec,
    Grade,
    HypothesisCheckSpec,
    HypothesisSpec,
    ModelSpec,
    ReasoningSpec,
    Result,
    SamplingParams,
    SamplingSpec,
    SeedsSpec,
    ServingSpec,
    StudySpec,
    Suite,
    Task,
    export_schemas,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "ArtifactSpec",
    "ComparisonSpec",
    "Completion",
    "ErrorType",
    "FairnessSpec",
    "Grade",
    "HypothesisCheckSpec",
    "HypothesisSpec",
    "ModelSpec",
    "ReasoningSpec",
    "Result",
    "SamplingParams",
    "SamplingSpec",
    "SeedsSpec",
    "ServingSpec",
    "StudySpec",
    "Suite",
    "Task",
    "export_schemas",
]
