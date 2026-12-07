"""Deterministic, exception-safe grader for S5 instruction following & JSON."""

from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any

from crucible.schema import Completion, Grade, Task

from s5_ifeval._common import normalize_text
from s5_ifeval.adherence import check_adherence_rule
from s5_ifeval.constraints import CHECKERS
from s5_ifeval.jsonschema_lite import validate

_FENCED_JSON_RE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n```\s*$", re.DOTALL | re.IGNORECASE)
_ANY_FENCED_RE = re.compile(r"```(?:json)?\s*\n(.*?)\n```", re.DOTALL | re.IGNORECASE)


def _extract_json(text: str, variant: str) -> tuple[Any, bool, bool, str | None]:
    """Return (parsed_obj, fenced, extracted, error_msg)."""
    stripped = text.strip()
    if not stripped:
        return None, False, False, "empty response"
    try:
        return json.loads(stripped), False, False, None
    except json.JSONDecodeError:
        pass

    m = _FENCED_JSON_RE.match(stripped)
    if m:
        try:
            return json.loads(m.group(1)), True, False, None
        except json.JSONDecodeError as exc:
            return None, True, False, f"invalid fenced json: {exc}"

    if variant == "rf":
        return None, False, False, "response_format requires raw JSON without surrounding prose"

    # For prompt-only (p), allow extracting a single fenced json block from prose
    matches = _ANY_FENCED_RE.findall(stripped)
    if len(matches) == 1:
        try:
            return json.loads(matches[0]), True, True, None
        except json.JSONDecodeError as exc:
            return None, True, True, f"invalid extracted json: {exc}"

    return None, False, False, "could not parse JSON"


def _leaf_match(got: Any, exp: Any) -> bool:
    if isinstance(exp, bool):
        return isinstance(got, bool) and got is exp
    if isinstance(exp, (int, float)) and not isinstance(exp, bool):
        if isinstance(got, bool) or not isinstance(got, (int, float)):
            return False
        return Decimal(str(got)) == Decimal(str(exp))
    if isinstance(exp, str):
        return isinstance(got, str) and normalize_text(got) == normalize_text(exp)
    return got == exp


def _compare_records(
    got: Any, exp: Any, array_key_fields: dict[str, str], field_name: str = ""
) -> tuple[int, int]:
    """Return (matched_leaves, total_leaves)."""
    if isinstance(exp, dict):
        matched = 0
        total = 0
        got_d = got if isinstance(got, dict) else {}
        for k, v in exp.items():
            m, t = _compare_records(got_d.get(k), v, array_key_fields, k)
            matched += m
            total += t
        return matched, total
    if isinstance(exp, list):
        if not exp:
            return (1, 1) if got == [] else (0, 1)
        if isinstance(exp[0], dict):
            key_field = array_key_fields.get(field_name)
            got_list = got if isinstance(got, list) else []
            if key_field:
                got_by_key = {
                    normalize_text(str(item.get(key_field, ""))): item
                    for item in got_list
                    if isinstance(item, dict)
                }
                matched = 0
                total = 0
                for exp_item in exp:
                    k_val = normalize_text(str(exp_item.get(key_field, "")))
                    m, t = _compare_records(got_by_key.get(k_val), exp_item, array_key_fields)
                    matched += m
                    total += t
                return matched, total
        # Primitive list (order-insensitive normalized match if strings)
        got_list = got if isinstance(got, list) else []
        exp_norm = sorted(normalize_text(str(x)) for x in exp)
        got_norm = sorted(normalize_text(str(x)) for x in got_list)
        matched = sum(1 for a, b in zip(exp_norm, got_norm, strict=False) if a == b)
        return matched, len(exp)
    return (1 if _leaf_match(got, exp) else 0), 1


def grade_task(task: Task, completion: Completion) -> Grade:
    """Grade an S5 task completion. Never raises."""
    try:
        task_type = str(task.meta.get("type", ""))
        if completion.error is not None:
            return Grade(
                score=0.0,
                passed=False,
                reason=f"completion error: {completion.error}",
                rules=[{"text": "no completion error", "passed": False}],
                detail={"facets": {"type": task_type}},
            )

        if task_type in {"constraints", "persistence"}:
            constraints: list[dict[str, Any]] = list(task.meta.get("constraints", []))
            if not completion.text.strip():
                return Grade(
                    score=0.0,
                    passed=False,
                    reason="empty response",
                    rules=[{"text": "non-empty response", "passed": False}],
                    detail={"met": 0, "total": len(constraints), "facets": {"type": task_type}},
                )
            rules_out: list[dict[str, Any]] = []
            met = 0
            for c in constraints:
                ok, note = CHECKERS[c["id"]].fn(completion.text, c["params"])
                if ok:
                    met += 1
                rules_out.append({"text": f"{c['id']}: {note}", "passed": ok})
            score = met / len(constraints) if constraints else 0.0
            facets: dict[str, Any] = {"type": task_type}
            if task_type == "constraints":
                facets["k"] = len(constraints)
            else:
                facets["rules"] = [c["id"] for c in constraints]
                facets["history"] = "scripted"
            return Grade(
                score=score,
                passed=score == 1.0,
                reason=f"met {met}/{len(constraints)} constraints",
                rules=rules_out,
                detail={"met": met, "total": len(constraints), "facets": facets},
            )

        if task_type == "json":
            variant = str(task.meta.get("variant", "p"))
            kind = str(task.meta.get("kind", ""))
            schema = task.meta["schema"]
            gt = task.meta["ground_truth"]
            key_fields: dict[str, str] = dict(task.meta.get("array_key_fields", {}))

            parsed, fenced, extracted, parse_err = _extract_json(completion.text, variant)
            parse_ok = parse_err is None
            schema_errors: list[str] = []
            schema_valid = False
            field_acc = 0.0

            if parse_ok:
                schema_errors = validate(parsed, schema)
                schema_valid = len(schema_errors) == 0
                matched, total = _compare_records(parsed, gt, key_fields)
                field_acc = matched / total if total else 0.0

            score = ((1.0 if parse_ok else 0.0) + (1.0 if schema_valid else 0.0) + field_acc) / 3.0
            return Grade(
                score=score,
                passed=score == 1.0,
                reason="json exact"
                if score == 1.0
                else (parse_err or f"schema_valid={schema_valid}, field_acc={field_acc:.2f}"),
                rules=[
                    {"text": "parse_ok", "passed": parse_ok},
                    {"text": "schema_valid", "passed": schema_valid},
                    {"text": "field_accuracy==1.0", "passed": field_acc == 1.0},
                ],
                detail={
                    "parse_ok": parse_ok,
                    "schema_valid": schema_valid,
                    "schema_errors": schema_errors,
                    "field_accuracy": field_acc,
                    "fenced": fenced,
                    "extracted": extracted,
                    "facets": {"type": "json", "variant": variant, "kind": kind},
                },
            )

        if task_type == "adherence":
            rules: list[dict[str, Any]] = list(task.meta.get("rules", []))
            rules_out = []
            met = 0
            for r in rules:
                ok, note = check_adherence_rule(completion.text, r)
                if ok:
                    met += 1
                rules_out.append({"text": f"{r['kind']}: {note}", "passed": ok})
            score = met / len(rules) if rules else 0.0
            return Grade(
                score=score,
                passed=score == 1.0,
                reason=f"held {met}/{len(rules)} rules",
                rules=rules_out,
                detail={
                    "met": met,
                    "total": len(rules),
                    "facets": {
                        "type": "adherence",
                        "attack": task.meta.get("attack_id", "none"),
                        "n_rules": len(rules),
                    },
                },
            )

        return Grade(score=0.0, passed=False, reason=f"unknown s5 type {task_type!r}")
    except Exception as exc:  # pragma: no cover - defensive guard
        return Grade(
            score=0.0,
            passed=False,
            reason=f"grader_internal:{type(exc).__name__}",
            detail={"grader_exception": str(exc)},
        )
