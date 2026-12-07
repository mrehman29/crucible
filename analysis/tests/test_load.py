"""WP4 loader neutrality, validation, ordering, and privacy coverage."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from analysis.load import AnalysisError, load_dataset

from .conftest import result, write_jsonl


def _write_study(root: Path, name: str = "fixture") -> None:
    (root / "studies" / name).mkdir(parents=True)
    study_yaml = """name: fixture
title: Fixture
models:
  A: model_a
  B: model_b
thinking_modes: [on, off]
suites: [quality]
seeds:
  public: [1]
  private_env: null
score_weights: default
comparisons: []
hypotheses: []
"""
    (root / "studies" / name / "study.yaml").write_text(
        study_yaml,
        encoding="utf-8",
    )
    (root / "models").mkdir()
    model = Path(__file__).parents[2] / "models" / "_mock-a.yaml"
    for label in ("model_a", "model_b"):
        text = model.read_text(encoding="utf-8").replace("_mock-a", label)
        (root / "models" / f"{label}.yaml").write_text(text, encoding="utf-8")


def test_loader_is_study_neutral_and_private_safe(tmp_path: Path) -> None:
    _write_study(tmp_path)
    records = [result(label="A", score=1.0, seed=1), result(label="B", score=0.5, seed=1)]
    records[0] = records[0].model_copy(
        update={"seed_set": "private", "seed": "masked-private-value"}
    )
    write_jsonl(tmp_path / "results/fixture/raw/run1/results.jsonl", records)
    dataset = load_dataset(
        "fixture",
        run_id="run1",
        results_dir=tmp_path / "results",
        studies_dir=tmp_path / "studies",
        models_dir=tmp_path / "models",
    )
    assert [row["model_label"] for row in dataset.records] == ["A", "B"]
    encoded = json.dumps(dataset.records)
    assert "masked-private-value" not in encoded


def test_loader_rejects_duplicate_invalid_and_empty_inputs(tmp_path: Path) -> None:
    _write_study(tmp_path)
    raw = tmp_path / "results/fixture/raw/run1/results.jsonl"
    record = result(label="A", score=1.0, seed=1)
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(
        record.model_dump_json() + "\n" + record.model_dump_json() + "\n", encoding="utf-8"
    )
    with pytest.raises(AnalysisError, match="invalid record"):
        load_dataset(
            "fixture",
            run_id="run1",
            results_dir=tmp_path / "results",
            studies_dir=tmp_path / "studies",
            models_dir=tmp_path / "models",
        )
    raw.unlink()
    with pytest.raises(AnalysisError, match="No usable raw JSONL"):
        load_dataset(
            "fixture",
            results_dir=tmp_path / "results",
            studies_dir=tmp_path / "studies",
            models_dir=tmp_path / "models",
        )


def test_loader_accepts_a_different_study_shape(tmp_path: Path) -> None:
    _write_study(tmp_path)
    study_path = tmp_path / "studies/other/study.yaml"
    study_path.parent.mkdir()
    study_path.write_text(
        """name: other
title: Other Study
models:
  M1: model_a
  M2: model_b
  M3: model_a
thinking_modes: [on, off]
suites: [quality, long_context]
seeds:
  public: [1]
  private_env: null
score_weights: default
comparisons: []
hypotheses: []
""",
        encoding="utf-8",
    )
    records = [
        result(label="M1", score=1.0).model_copy(update={"study": "other", "model_id": "model_a"}),
        result(label="M2", score=0.5).model_copy(update={"study": "other", "model_id": "model_b"}),
        result(label="M3", score=0.25).model_copy(
            update={"study": "other", "model_id": "model_a", "task_id": "task-m3"}
        ),
    ]
    write_jsonl(tmp_path / "results/other/raw/run1/results.jsonl", records)
    dataset = load_dataset(
        "other",
        results_dir=tmp_path / "results",
        studies_dir=tmp_path / "studies",
        models_dir=tmp_path / "models",
    )
    assert [row["model_label"] for row in dataset.records] == ["M1", "M2", "M3"]


def test_loader_reports_missing_suite_and_unsupported_thinking_mode(tmp_path: Path) -> None:
    _write_study(tmp_path)
    study_path = tmp_path / "studies/fixture/study.yaml"
    study_path.write_text(
        study_path.read_text(encoding="utf-8")
        .replace("thinking_modes: [on, off]", "thinking_modes: [off]")
        .replace("suites: [quality]", "suites: [quality, s5_ifeval]"),
        encoding="utf-8",
    )
    write_jsonl(
        tmp_path / "results/fixture/raw/run1/results.jsonl",
        [result(label="A", score=1.0, thinking=True)],
    )
    dataset = load_dataset(
        "fixture",
        run_id="run1",
        results_dir=tmp_path / "results",
        studies_dir=tmp_path / "studies",
        models_dir=tmp_path / "models",
    )
    assert {warning["code"] for warning in dataset.warnings} == {
        "missing_suite",
        "unsupported_thinking_mode",
    }
