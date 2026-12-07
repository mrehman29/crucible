"""Shared Instance dataclass for S4 puzzle families."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Instance:
    """A single solver-verified S4 puzzle instance."""

    prompt_body: str
    spec: dict[str, Any]
    answer: str
    answer_kind: str
    difficulty_metric: float
