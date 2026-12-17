"""Hypothesis metrics the analysis engine can evaluate.

Shared by study validation (save, run preflight, analysis load) and the analysis engine,
without importing the analysis package. A study suite id is also accepted as a metric.
"""

from __future__ import annotations

from collections.abc import Iterable

# Metrics with an explicit value mapping in ``analysis.stats``. Others (for example
# ``ttft_s`` or ``peak_vram_gb``) are recorded per result but cannot yet be hypothesis
# metrics: they are rejected rather than silently evaluated on task scores.
SUPPORTED_HYPOTHESIS_METRICS: frozenset[str] = frozenset({"crucible_score", "gen_tok_per_s"})


def is_supported_hypothesis_metric(metric: str, study_suites: Iterable[str]) -> bool:
    """True when ``metric`` is a supported metric or one of the study's own suite ids."""
    return metric in SUPPORTED_HYPOTHESIS_METRICS or metric in set(study_suites)


def unsupported_metric_message(hypothesis_id: str, metric: str) -> str:
    supported = ", ".join(sorted(SUPPORTED_HYPOTHESIS_METRICS))
    return (
        f"Hypothesis {hypothesis_id!r}: metric {metric!r} is not supported by the analysis "
        f"engine (supported: {supported}, or one of the study's suite ids)"
    )
