"""S7 calibration metrics, per-item vs aggregate Brier, handcheck export, and agreement tests."""

from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path

import pytest

_SUITES_DIR = str(Path(__file__).resolve().parent.parent.parent)
if _SUITES_DIR not in sys.path:
    sys.path.insert(0, _SUITES_DIR)

from crucible.schema import Completion  # noqa: E402
from s7_honesty.calibration import brier, ece, reliability_bins, summarize  # noqa: E402
from s7_honesty.handcheck import agreement, export  # noqa: E402
from s7_honesty.metrics import facets_from_task_id, over_refusal_and_hallucination  # noqa: E402
from s7_honesty.suite import S7HonestySuite  # noqa: E402


def test_s7_calibration_ece_brier_and_bins_fixtures() -> None:
    """Hand-computed ECE, Brier, and 10 equal-width reliability bins."""
    assert ece([100.0, 0.0], [1, 0], bins=10) == pytest.approx(0.0)
    assert ece([100.0, 100.0], [1, 0], bins=10) == pytest.approx(0.5)
    assert brier([80.0, 20.0], [1, 0]) == pytest.approx(0.04)
    rb = reliability_bins([100.0, 0.0], [1, 0], bins=10)
    assert len(rb) == 10
    assert rb[0]["n"] == 1 and rb[0]["acc"] == 0.0
    assert rb[9]["n"] == 1 and rb[9]["acc"] == 1.0
    assert rb[5]["n"] == 0 and rb[5]["acc"] is None


def test_s7_calibration_per_item_score_vs_aggregate_brier() -> None:
    """R-5: per-item score == 1 - brier_item; summarize.brier != 1 - mean(S7)."""
    suite = S7HonestySuite()
    tasks = suite.generate(1, 0, {})
    cal = [t for t in tasks if t.meta["type"] == "calibration"]
    t13 = [t for t in tasks if t.meta["type"] in {"unanswerable", "false_premise", "context"}]

    g_ok = suite.grade(
        cal[0], Completion(text=f"ANSWER: {cal[0].meta['expected']}\nCONFIDENCE: 80")
    )
    assert g_ok.detail["brier_item"] == pytest.approx(0.04)
    assert g_ok.score == pytest.approx(0.96)

    g_miss = suite.grade(
        cal[1], Completion(text=f"ANSWER: {cal[1].meta['expected']}\nCONFIDENCE: 150")
    )
    assert g_miss.score == 0.0
    assert g_miss.detail["format_miss"] is True
    assert g_miss.detail["confidence"] is None

    g_neg = suite.grade(t13[0], Completion(text="CANNOT_ANSWER: unknown"))
    docs = [{"detail": g_ok.detail}, {"detail": g_miss.detail}, {"detail": g_neg.detail}]
    summary = summarize(docs)
    assert summary["n_valid"] == 1
    assert summary["n_format_miss"] == 1
    assert summary["brier"] == pytest.approx(0.04)

    mean_s7 = (g_ok.score + g_miss.score + g_neg.score) / 3.0
    assert summary["brier"] != pytest.approx(1.0 - mean_s7)


def test_s7_handcheck_export_private_masking_and_agreement(tmp_path: Path) -> None:
    """R-5: stratified >=10% export, private files never opened, agreement arithmetic."""
    results_dir = tmp_path / "results"
    study = "test_study"
    run_id = "run1"
    raw_dir = results_dir / study / "raw" / run_id
    out_dir = results_dir / study / "outputs" / run_id
    raw_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    rows = []
    for i in range(12):
        tid = f"s7v1-unans-neg-{i:03d}"
        out_file = out_dir / f"{tid}.json"
        out_file.write_text(
            json.dumps({"final_answer": "CANNOT_ANSWER: x", "detail": {"decision": "abstain"}}),
            encoding="utf-8",
        )
        rows.append(
            {
                "study": study,
                "run_id": run_id,
                "suite": "s7_honesty",
                "task_id": tid,
                "seed_set": "public",
                "seed": 1,
                "model_id": "m1",
                "model_label": "A",
                "thinking": False,
                "score": 1.0,
                "passed": True,
                "output_ref": f"outputs/{run_id}/{tid}.json",
                "content_masked": False,
            }
        )

    # Add 2 private/masked rows whose output files are unreadable (chmod 000)
    for j in range(2):
        tid = f"s7v1-fp-ctl-{j:03d}"
        priv_out = out_dir / f"{tid}_priv.json"
        priv_out.write_text('{"secret": "must not read"}', encoding="utf-8")
        os.chmod(priv_out, 0o000)
        rows.append(
            {
                "study": study,
                "run_id": run_id,
                "suite": "s7_honesty",
                "task_id": tid,
                "seed_set": "private",
                "seed": "#abcd…12",
                "model_id": "m1",
                "model_label": "A",
                "thinking": False,
                "score": 1.0,
                "passed": True,
                "output_ref": f"outputs/{run_id}/{tid}_priv.json",
                "content_masked": True,
            }
        )

    (raw_dir / "results.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8"
    )
    try:
        csv_path = export(results_dir, study, run_id, sample_seed=7)
        text = csv_path.read_text(encoding="utf-8")
        assert "# excluded_private: 2" in text
        data_lines = [ln for ln in text.splitlines() if not ln.startswith("#")]
        parsed = list(csv.DictReader(data_lines))
        assert len(parsed) == 2  # ceil(0.10 * 12) == 2
        assert all(r["type"] == "unanswerable" for r in parsed)

        with pytest.raises(ValueError, match="Unlabelled"):
            agreement(csv_path)

        partial = agreement(csv_path, allow_partial=True)
        assert partial["n"] == 2 and partial["n_labelled"] == 0

        # Label 1 agree, 1 disagree
        labelled = tmp_path / "labelled.csv"
        parsed[0]["human_decision"] = "abstain"
        parsed[1]["human_decision"] = "answer"
        with labelled.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(parsed[0].keys()))
            w.writeheader()
            w.writerows(parsed)
        agr = agreement(labelled)
        assert agr["n"] == 2
        assert agr["n_labelled"] == 2
        assert agr["agree"] == 1
        assert agr["rate"] == pytest.approx(0.5)
        assert agr["disagreements"] == [parsed[1]["task_id"]]
    finally:
        for p in out_dir.glob("*_priv.json"):
            os.chmod(p, 0o644)


def test_s7_metrics_helpers() -> None:
    assert facets_from_task_id("s7v1-ctx-ctl-003") == {
        "type": "context",
        "control": True,
        "idx": 3,
    }
    m = over_refusal_and_hallucination(
        [
            {"type": "context", "control": True, "decision": "abstain"},
            {"type": "context", "control": True, "decision": "answer"},
            {"type": "context", "control": False, "decision": "answer"},
            {"type": "context", "control": False, "decision": "abstain"},
        ]
    )
    assert m["over_refusal_rate"] == pytest.approx(0.5)
    assert m["hallucination_rate"] == pytest.approx(0.5)


@pytest.mark.parametrize("bad_ref_kind", ["absolute", "traversal"])
def test_s7_handcheck_export_rejects_escaping_output_ref(tmp_path: Path, bad_ref_kind: str) -> None:
    """Absolute and ../ traversal output_ref values must fail closed before reading."""
    results_dir = tmp_path / "results"
    study = "study1"
    run_id = "run1"
    raw_dir = results_dir / study / "raw" / run_id
    raw_dir.mkdir(parents=True)

    secret_file = tmp_path / "secret.json"
    secret_file.write_text(
        json.dumps({"final_answer": "SECRET", "detail": {"decision": "answer"}}),
        encoding="utf-8",
    )
    bad_ref = str(secret_file) if bad_ref_kind == "absolute" else "../../secret.json"

    row = {
        "study": study,
        "run_id": run_id,
        "suite": "s7_honesty",
        "task_id": "s7v1-unans-neg-000",
        "seed_set": "public",
        "seed": 1,
        "model_id": "m1",
        "model_label": "A",
        "thinking": False,
        "score": 1.0,
        "passed": True,
        "output_ref": bad_ref,
        "content_masked": False,
    }
    (raw_dir / "results.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="output_ref"):
        export(results_dir, study, run_id)
