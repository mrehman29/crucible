"""Small schema-valid fixtures shared by WP4 tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from crucible.schema import ErrorType, Result, StudySpec

from analysis.load import Dataset


def make_study(
    *, suites: list[str] | None = None, hypotheses: list[dict[str, Any]] | None = None
) -> StudySpec:
    return StudySpec.model_validate(
        {
            "name": "fixture",
            "title": "Fixture Study",
            "models": {"A": "model_a", "B": "model_b"},
            "thinking_modes": ["on", "off"],
            "suites": suites or ["quality", "s6_efficiency"],
            "seeds": {"public": [1], "private_env": None},
            "score_weights": "default",
            "comparisons": [{"id": "C1", "a": "A", "b": "B", "question": "compare"}],
            "hypotheses": hypotheses or [],
        }
    )


def make_dataset(
    tmp_path: Path, *, records: list[Result], study: StudySpec | None = None
) -> Dataset:
    spec = study or make_study()
    return Dataset(
        study=spec,
        study_name=spec.name,
        run_id="run1",
        records=tuple(record.model_dump(mode="json", exclude={"seed"}) for record in records),
        source_files=("fixture.jsonl",),
        errors=(),
        warnings=(),
        models={
            "A": {"id": "model_a", "display_name": "A", "tags": {}, "engine": "engine"},
            "B": {"id": "model_b", "display_name": "B", "tags": {}, "engine": "engine"},
        },
        analysis_dir=tmp_path / "results" / spec.name / "analysis",
    )


def result(
    *,
    label: str,
    score: float,
    suite: str = "quality",
    thinking: bool = False,
    seed: int = 1,
    error: ErrorType | None = None,
    tok_per_s: float = 0.0,
    ttft_s: float = 0.0,
    env: dict[str, Any] | None = None,
) -> Result:
    return Result(
        study="fixture",
        run_id="run1",
        suite=suite,
        task_id=f"task-{seed}-{thinking}-{suite}",
        seed_set="public",
        seed=seed,
        model_id=f"model_{label.lower()}",
        model_label=label,
        model_tags={"group": label},
        thinking=thinking,
        score=score,
        passed=score == 1.0,
        error=error,
        tok_per_s=tok_per_s,
        ttft_s=ttft_s,
        output_ref=f"outputs/{seed}.json",
        env=env or {"engine": "engine", "engine_version": "1", "backend_version": "1"},
    )


def write_jsonl(path: Path, records: list[Result]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(record.model_dump_json() for record in records) + "\n", encoding="utf-8"
    )
