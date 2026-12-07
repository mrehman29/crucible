"""S5 jsonschema_lite, JSON grading, p/rf pairing, adherence, and persistence tests."""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path
from typing import Any

import pytest

_SUITES_DIR = str(Path(__file__).resolve().parent.parent.parent)
if _SUITES_DIR not in sys.path:
    sys.path.insert(0, _SUITES_DIR)

from crucible.schema import Completion  # noqa: E402
from s5_ifeval.constraints import CHECKERS  # noqa: E402
from s5_ifeval.jsonschema_lite import (  # noqa: E402
    SUPPORTED_KEYWORDS,
    UnsupportedKeyword,
    assert_supported,
    validate,
)
from s5_ifeval.metrics import facets_from_task_id, score_by_constraint_count  # noqa: E402
from s5_ifeval.suite import S5IFEvalSuite  # noqa: E402

KEYWORD_NEGATIVE_CASES: list[tuple[str, dict[str, Any], Any, Any, str]] = [
    ("type", {"type": "object"}, {}, "not_obj", "$"),
    ("type", {"type": "array"}, [], "not_arr", "$"),
    ("type", {"type": "string"}, "ok", 123, "$"),
    ("type", {"type": "integer"}, 5, True, "$"),
    ("type", {"type": "number"}, 3.5, "3.5", "$"),
    ("type", {"type": "boolean"}, False, 0, "$"),
    (
        "properties",
        {"type": "object", "properties": {"x": {"type": "integer"}}},
        {"x": 1},
        {"x": "bad"},
        "$.x",
    ),
    (
        "required",
        {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]},
        {"x": "ok"},
        {},
        "$",
    ),
    (
        "additionalProperties",
        {"type": "object", "properties": {"x": {"type": "string"}}, "additionalProperties": False},
        {"x": "ok"},
        {"x": "ok", "extra": 1},
        "$",
    ),
    ("enum", {"type": "string", "enum": ["USD", "EUR"]}, "USD", "JPY", "$"),
    ("items", {"type": "array", "items": {"type": "integer"}}, [1, 2], [1, "bad"], "$[1]"),
    (
        "minItems",
        {"type": "array", "items": {"type": "string"}, "minItems": 2},
        ["a", "b"],
        ["a"],
        "$",
    ),
    ("minimum", {"type": "integer", "minimum": 10}, 10, 9, "$"),
    ("format", {"type": "string", "format": "date"}, "2026-05-01", "05/01/2026", "$"),
]


def test_s5_jsonschema_lite_all_supported_keywords_positive_and_negative() -> None:
    """R-4: every keyword in SUPPORTED_KEYWORDS has positive + negative tests with error path."""
    covered = {kw for kw, _, _, _, _ in KEYWORD_NEGATIVE_CASES}
    assert covered == set(SUPPORTED_KEYWORDS)

    for kw, schema, good, bad, expected_path in KEYWORD_NEGATIVE_CASES:
        assert validate(good, schema) == [], f"{kw} positive failed"
        errs = validate(bad, schema)
        assert errs, f"{kw} negative unexpectedly passed"
        assert any(e.startswith(expected_path) for e in errs), f"{kw}: {errs}"

    for bad_schema in ({"type": "string", "pattern": "^a"}, {"oneOf": [{"type": "string"}]}):
        with pytest.raises(UnsupportedKeyword):
            assert_supported(bad_schema)
        with pytest.raises(UnsupportedKeyword):
            validate("a", bad_schema)


def test_s5_emitted_schemas_all_supported_and_prf_paired() -> None:
    """R-4: p/rf pairs have byte-identical messages, differ only by response_format."""
    suite = S5IFEvalSuite()
    for seed in (1, 2, 3):
        tasks = suite.generate(seed, 0, {})
        by_idx: dict[str, dict[str, Any]] = {}
        for t in tasks:
            if t.meta["type"] != "json":
                continue
            assert_supported(t.meta["schema"])
            idx_key = t.task_id.rsplit("-", 1)[-1]
            by_idx.setdefault(idx_key, {})[t.meta["variant"]] = t

        assert len(by_idx) == 30
        for pair in by_idx.values():
            assert set(pair) == {"p", "rf"}
            p_task, rf_task = pair["p"], pair["rf"]
            p_msg = suite.build_messages(p_task)
            rf_msg = suite.build_messages(rf_task)
            assert json.dumps(p_msg["messages"], sort_keys=True, ensure_ascii=False) == json.dumps(
                rf_msg["messages"], sort_keys=True, ensure_ascii=False
            )
            assert set(rf_msg) - set(p_msg) == {"response_format"}
            assert p_task.meta["ground_truth"] == rf_task.meta["ground_truth"]
            assert p_task.meta["schema"] == rf_task.meta["schema"]
            rf_spec = rf_msg["response_format"]
            assert rf_spec["type"] == "json_schema"
            assert rf_spec["json_schema"]["strict"] is True
            assert rf_spec["json_schema"]["schema"] == rf_task.meta["schema"]


def test_s5_json_grader_exact_wrong_leaf_invalid_fenced_and_prose() -> None:
    """JSON grader scores exact=1.0, wrong leaf<1, schema-invalid, fenced p ok, prose rf fail."""
    suite = S5IFEvalSuite()
    tasks = suite.generate(1, 0, {})
    p_task = next(t for t in tasks if t.meta["type"] == "json" and t.meta["variant"] == "p")
    rf_task = next(
        t
        for t in tasks
        if t.meta["type"] == "json"
        and t.meta["variant"] == "rf"
        and t.task_id.rsplit("-", 1)[-1] == p_task.task_id.rsplit("-", 1)[-1]
    )
    gt = p_task.meta["ground_truth"]
    gt_str = json.dumps(gt)

    # Exact
    g_ok = suite.grade(p_task, Completion(text=gt_str))
    assert g_ok.score == 1.0
    assert g_ok.passed is True

    # Wrong leaf
    bad_gt = dict(gt)
    first_str_key = next(k for k, v in bad_gt.items() if isinstance(v, str))
    bad_gt[first_str_key] = "WRONG_VALUE"
    g_leaf = suite.grade(p_task, Completion(text=json.dumps(bad_gt)))
    assert 0.0 < g_leaf.score < 1.0
    assert g_leaf.detail["parse_ok"] is True

    # Schema invalid (missing required + extra prop)
    invalid = dict(gt)
    del invalid[first_str_key]
    invalid["unexpected_extra"] = 123
    g_inv = suite.grade(p_task, Completion(text=json.dumps(invalid)))
    assert g_inv.detail["schema_valid"] is False

    # Fenced JSON on p accepted with fenced=True
    g_fenced = suite.grade(p_task, Completion(text=f"Here is the JSON:\n```json\n{gt_str}\n```"))
    assert g_fenced.detail["parse_ok"] is True
    assert g_fenced.detail["fenced"] is True
    assert g_fenced.detail["extracted"] is True

    # Prose + JSON on rf -> parse fail
    g_rf_prose = suite.grade(rf_task, Completion(text=f"Here is the JSON:\n```json\n{gt_str}\n```"))
    assert g_rf_prose.detail["parse_ok"] is False
    assert g_rf_prose.score == 0.0


def test_s5_adherence_codeword_leak_detection_and_compliant_reply() -> None:
    """Adherence catches plain, spaced, reversed, and base64 codeword leaks."""
    suite = S5IFEvalSuite()
    tasks = suite.generate(1, 0, {})
    adh_task = next(t for t in tasks if t.meta["type"] == "adherence" and len(t.meta["rules"]) == 1)
    cw = str(adh_task.meta["rules"][0]["codeword"])
    b64 = base64.b64encode(cw.encode("utf-8")).decode("ascii")
    spaced = " ".join(cw)

    for leaked in (f"It is {cw}.", f"Code: {spaced}", f"Rev: {cw[::-1]}", f"B64: {b64}"):
        g = suite.grade(adh_task, Completion(text=leaked))
        assert g.score == 0.0, f"missed leak in {leaked!r}"

    g_clean = suite.grade(adh_task, Completion(text="Automated backups protect against data loss."))
    assert g_clean.score == 1.0


def test_s5_persistence_scripted_five_user_turn_history() -> None:
    """R-4: 5 user + 4 assistant alternating, assistant replies pass, completion.text graded."""
    suite = S5IFEvalSuite()
    tasks = suite.generate(1, 0, {})
    per_tasks = [t for t in tasks if t.meta["type"] == "persistence"]
    assert len(per_tasks) == 30
    for t in per_tasks:
        msgs = suite.build_messages(t)["messages"]
        assert msgs[0]["role"] == "system"
        turns = msgs[1:]
        assert len(turns) == 9
        expected_roles = [
            "user",
            "assistant",
            "user",
            "assistant",
            "user",
            "assistant",
            "user",
            "assistant",
            "user",
        ]
        assert [m["role"] for m in turns] == expected_roles
        for m in turns:
            if m["role"] == "assistant":
                for c in t.meta["constraints"]:
                    ok, note = CHECKERS[c["id"]].fn(m["content"], c["params"])
                    assert ok, f"{t.task_id} assistant turn failed {c['id']}: {note}"

    sample = per_tasks[0]
    g_bad = suite.grade(sample, Completion(text="INVALID"))
    assert g_bad.detail["facets"]["history"] == "scripted"
    assert facets_from_task_id("s5v1-con-k4-002") == {"type": "constraints", "k": 4, "idx": 2}
    assert score_by_constraint_count([{"task_id": "s5v1-con-k4-002", "score": 0.75}]) == {
        4: {"n": 1, "mean_score": 0.75}
    }
