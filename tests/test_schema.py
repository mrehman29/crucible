"""Tests for frozen contracts in crucible/schema.py."""

from __future__ import annotations

import pytest
from crucible.schema import (
    Completion,
    Grade,
    ModelSpec,
    Result,
    StudySpec,
    Suite,
    Task,
    export_schemas,
)
from crucible.smoke_suite import SmokeMathSuite
from pydantic import ValidationError


def test_result_jsonl_round_trip() -> None:
    res = Result(
        study="_ci_smoke",
        run_id="2026-12-07T00-00Z_test",
        suite="_smoke_math",
        task_id="smoke-math-0000",
        seed_set="public",
        seed=1,
        model_id="_mock-a",
        model_label="A",
        model_tags={"family": "mock", "bits": 4},
        thinking=True,
        sampling={"temperature": 0.6, "top_p": 0.95, "top_k": 20, "min_p": 0.0, "seed": 1},
        score=1.0,
        passed=True,
        error=None,
        prompt_tokens=20,
        completion_tokens=4,
        reasoning_tokens=2,
        ttft_s=0.05,
        latency_s=0.1,
        tok_per_s=40.0,
        server_stats={"ttft_s": 0.04, "tok_per_s": 50.0},
        output_ref="outputs/run1/smoke-math-0000__mock-a__t1__s1.json",
        env={"host": "127.0.0.1", "backend": "openai_compat", "remote": False},
        meta={"turns": 1},
        content_masked=False,
    )
    raw_json = res.model_dump_json()
    parsed = Result.model_validate_json(raw_json)
    assert parsed == res


def test_grade_score_bounds() -> None:
    with pytest.raises(ValidationError):
        Grade(score=1.5, passed=True)
    with pytest.raises(ValidationError):
        Grade(score=-0.1, passed=False)
    g = Grade(score=0.5, passed=False, reason="partial")
    assert g.score == 0.5


def test_model_spec_rejects_literal_secret_in_api_key_env() -> None:
    with pytest.raises(ValidationError):
        ModelSpec(
            id="bad-model",
            display_name="Bad",
            artifact={"format": "api", "hf_repo": "a/b", "hf_file": "x"},
            serving={
                "backend": "openai_compat",
                "engine": "api",
                "server_model_key": "m",
                "endpoint": "http://127.0.0.1:8080/v1",
                "api_key_env": "sk-secret-value",
                "ctx_len": 4096,
            },
            reasoning={"supports_thinking": False, "toggle": "none"},
            sampling={"default": {"temperature": 0.2, "top_p": 0.9, "top_k": 20, "min_p": 0.0}},
            license="MIT",
        )


def test_export_schemas_contains_all_contracts() -> None:
    schemas = export_schemas()
    assert set(schemas.keys()) == {
        "Task",
        "Completion",
        "Grade",
        "Result",
        "ModelSpec",
        "StudySpec",
    }
    for schema in schemas.values():
        assert "properties" in schema


def test_suite_protocol_compliance() -> None:
    suite = SmokeMathSuite()
    assert isinstance(suite, Suite)
    tasks = suite.generate(seed=42, n=2, options={})
    assert len(tasks) == 2
    assert isinstance(tasks[0], Task)
    payload = suite.build_messages(tasks[0])
    assert "messages" in payload
    grade = suite.grade(tasks[0], Completion(text=str(tasks[0].meta["expected"])))
    assert grade.score == 1.0
    assert grade.passed is True


def test_study_spec_validates_name() -> None:
    with pytest.raises(ValidationError):
        StudySpec(
            name="Invalid Name!",
            title="Bad",
            models={"A": "_mock-a", "B": "_mock-b"},
            thinking_modes=["off"],
            suites=["_smoke_math"],
            seeds={"public": [1]},
        )
