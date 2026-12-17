"""Tests for crucible/config.py."""

from __future__ import annotations

from pathlib import Path

import yaml
from crucible.config import (
    expand_env_vars,
    load_model_spec,
    load_study_spec,
    validate_model_data,
    validate_study_data,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_expand_env_vars() -> None:
    env = {"CRUCIBLE_ENDPOINT": "http://10.0.0.5:1234/v1"}
    data = {
        "a": "${CRUCIBLE_ENDPOINT:-http://localhost:1234/v1}",
        "b": "${MISSING_VAR:-fallback}",
        "c": "${MISSING_VAR}",
        "nested": ["${MISSING_VAR:-x}"],
    }
    out = expand_env_vars(data, env)
    assert out["a"] == "http://10.0.0.5:1234/v1"
    assert out["b"] == "fallback"
    assert out["c"] == ""
    assert out["nested"] == ["x"]


def test_load_mock_models_and_ci_smoke_study() -> None:
    m_a = load_model_spec(REPO_ROOT / "models" / "_mock-a.yaml")
    m_b = load_model_spec(REPO_ROOT / "models" / "_mock-b.yaml")
    assert m_a.id == "_mock-a"
    assert m_b.reasoning.supports_thinking is False

    study = load_study_spec(REPO_ROOT / "studies" / "_ci_smoke", models_dir=REPO_ROOT / "models")
    assert study.name == "_ci_smoke"
    assert study.models == {"A": "_mock-a", "B": "_mock-b"}


def test_validate_model_id_mismatch_and_secret_literal() -> None:
    raw = yaml.safe_load((REPO_ROOT / "models" / "_mock-a.yaml").read_text())
    raw["serving"]["api_key_env"] = "sk-12345"
    _, res = validate_model_data(raw, expected_id="other-id", file_label="models/other-id.yaml")
    assert res.valid is False
    codes = {e.code for e in res.errors}
    assert "secret_literal_rejected" in codes
    assert "id_filename_mismatch" in codes


def test_validate_study_cross_references_and_g22() -> None:
    bad_study = {
        "name": "bad-study",
        "title": "Bad",
        "models": {"M1": "_mock-a"},  # < 2 models -> too_few_models
        "thinking_modes": ["on"],
        "suites": ["nonexistent_suite"],
        "seeds": {"public": []},
        "comparisons": [{"id": "C1", "a": "M1", "b": "M9", "question": "?"}],
        "hypotheses": [
            {
                "id": "H1",
                "text": "Bad",
                "check": {"metric": "unknown_metric", "compare": ["M1", "M9"], "expect": ">="},
            }
        ],
    }
    _, res = validate_study_data(
        bad_study,
        models_dir=REPO_ROOT / "models",
        strict_suites=True,
        file_label="studies/bad-study/study.yaml",
    )
    assert res.valid is False
    codes = {e.code for e in res.errors}
    assert "too_few_models" in codes
    assert "unknown_suite" in codes
    assert "unknown_model_label" in codes
    assert "unknown_metric" in codes
    assert "no_public_seeds" in codes
    assert all("studies/bad-study/study.yaml:" in e.path for e in res.errors)


def test_validate_study_too_many_models() -> None:
    study = {
        "name": "many",
        "title": "Many",
        "models": {f"M{i}": "_mock-a" for i in range(9)},
        "thinking_modes": ["off"],
        "suites": ["_smoke_math"],
        "seeds": {"public": [1, 2, 3]},
    }
    _, res = validate_study_data(study, models_dir=REPO_ROOT / "models")
    assert res.valid is False
    assert any(e.code == "too_many_models" for e in res.errors)


def test_s3_exceeds_ctx_error_and_allow_overflow_warning() -> None:
    study = {
        "name": "ctx-test",
        "title": "Context Test",
        "models": {"A": "_mock-a", "B": "_mock-b"},
        "thinking_modes": ["off"],
        "suites": ["_smoke_math"],
        "suite_options": {"s3_longctx": {"lengths": [4096, 8192]}},  # + 512 max_tokens > 8192
        "seeds": {"public": [1, 2, 3]},
    }
    _, res_err = validate_study_data(study, models_dir=REPO_ROOT / "models")
    assert res_err.valid is False
    assert any(e.code == "s3_exceeds_ctx" for e in res_err.errors)

    study["suite_options"]["s3_longctx"]["allow_overflow"] = True
    _, res_warn = validate_study_data(study, models_dir=REPO_ROOT / "models")
    assert res_warn.valid is True
    assert any(w.code == "s3_exceeds_ctx" for w in res_warn.warnings)


def test_s17_s3_unbounded_max_tokens_null_and_quantduel_allow_overflow() -> None:
    # QuantDuel has max_tokens: null and allow_overflow: true -> valid with s3_exceeds_ctx warning
    raw_qd = yaml.safe_load((REPO_ROOT / "studies" / "quantduel" / "study.yaml").read_text())
    _, res_qd = validate_study_data(
        raw_qd,
        models_dir=REPO_ROOT / "models",
        expected_name="quantduel",
        strict_suites=False,
    )
    assert res_qd.valid is True
    assert any(w.code == "s3_exceeds_ctx" for w in res_qd.warnings)

    # Removing allow_overflow makes it an error
    del raw_qd["suite_options"]["s3_longctx"]["allow_overflow"]
    _, res_err = validate_study_data(
        raw_qd,
        models_dir=REPO_ROOT / "models",
        expected_name="quantduel",
        strict_suites=False,
    )
    assert res_err.valid is False
    assert any(e.code == "s3_exceeds_ctx" for e in res_err.errors)


def test_s10_study_name_folder_mismatch() -> None:
    raw = yaml.safe_load((REPO_ROOT / "studies" / "_ci_smoke" / "study.yaml").read_text())
    _, res = validate_study_data(
        raw,
        models_dir=REPO_ROOT / "models",
        expected_name="different-folder",
    )
    assert res.valid is False
    assert any(e.code == "name_folder_mismatch" for e in res.errors)


def test_s6_unknown_backend_and_toggle_validated() -> None:
    raw = yaml.safe_load((REPO_ROOT / "models" / "_mock-a.yaml").read_text())
    raw["serving"]["backend"] = "nonexistent_backend"
    raw["reasoning"]["toggle"] = "nonexistent_toggle"
    _, res = validate_model_data(raw, expected_id="_mock-a")
    assert res.valid is False
    codes = {e.code for e in res.errors}
    assert "unknown_backend" in codes
    assert "unknown_toggle" in codes


def _metric_study(metric: str) -> dict[str, object]:
    return {
        "name": "metrics",
        "title": "Metrics",
        "models": {"M1": "_mock-a", "M2": "_mock-b"},
        "thinking_modes": ["off"],
        "suites": ["_smoke_math"],
        "seeds": {"public": [1, 2, 3]},
        "hypotheses": [
            {
                "id": "H1",
                "text": "metric check",
                "check": {"metric": metric, "compare": ["M1", "M2"], "expect": ">="},
            }
        ],
    }


def test_validate_study_accepts_only_metrics_the_analysis_engine_evaluates() -> None:
    for metric in ("crucible_score", "gen_tok_per_s", "_smoke_math"):
        _, res = validate_study_data(_metric_study(metric), models_dir=REPO_ROOT / "models")
        assert res.valid, (metric, res.errors)
    # Recorded per result but with no hypothesis value mapping; a registered suite that the
    # study does not run has no data either.
    for metric in ("ttft_s", "peak_vram_gb", "s1_coding"):
        _, res = validate_study_data(
            _metric_study(metric),
            models_dir=REPO_ROOT / "models",
            known_suites={"_smoke_math", "s1_coding"},
        )
        assert not res.valid
        issue = next(e for e in res.errors if e.code == "unknown_metric")
        assert "not supported by the analysis engine" in issue.message
        assert issue.path.endswith("hypotheses[0].check.metric")


def test_malformed_serving_and_seeds_shapes_are_validation_errors_not_crashes() -> None:
    import pytest

    raw = yaml.safe_load((REPO_ROOT / "models" / "_mock-a.yaml").read_text())
    for bad in ("wrong", ["endpoint", "x"], [], 7, None, {}):
        data = {**raw, "serving": bad}
        spec, res = validate_model_data(data, expected_id="_mock-a")
        assert spec is None and res.valid is False, bad
        assert any("serving" in e.path for e in res.errors), bad
    # Absent serving is a field error too, not an exception.
    _, res = validate_model_data({k: v for k, v in raw.items() if k != "serving"})
    assert res.valid is False
    # The secret-literal guard still applies to a well-formed mapping.
    _, res = validate_model_data({**raw, "serving": {**raw["serving"], "api_key_env": "sk-1"}})
    assert "secret_literal_rejected" in {e.code for e in res.errors}

    study = yaml.safe_load((REPO_ROOT / "studies" / "_ci_smoke" / "study.yaml").read_text())
    for bad in ("wrong", [1, 2]):
        try:
            spec, res = validate_study_data(
                {**study, "seeds": bad}, models_dir=REPO_ROOT / "models"
            )
        except AttributeError as exc:  # pragma: no cover - the regression
            pytest.fail(f"malformed seeds raised {exc!r}")
        assert spec is None and res.valid is False
