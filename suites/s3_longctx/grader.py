"""Deterministic, exception-safe grader for s3_longctx with G19 detail shape."""

from __future__ import annotations

import re
from typing import Any

from crucible.schema import Completion, Grade, Task

from s3_longctx._common import normalize_text, parse_answer_line, parse_numeric
from s3_longctx.render import render_messages


def _match_value(got: str | None, expected: str) -> str:
    """Return 'exact', 'numeric', or 'mismatch'."""
    if got is None or not got.strip():
        return "mismatch"
    if normalize_text(got) == normalize_text(expected):
        return "exact"
    d_exp = parse_numeric(expected)
    d_got = parse_numeric(got)
    if d_exp is not None and d_got is not None and d_exp == d_got:
        return "numeric"
    return "mismatch"


def _parse_multi_needle_pairs(raw: str) -> dict[str, str]:
    pairs: dict[str, str] = {}
    for part in re.split(r"[;\n]+", raw):
        if "=" in part:
            k, v = part.split("=", 1)
            pairs[normalize_text(k)] = normalize_text(v)
    return pairs


def grade_task(task: Task, completion: Completion) -> Grade:
    """Grade an S3 long-context task completion. Never raises."""
    try:
        t_type = str(task.meta.get("type", ""))
        length_bucket = task.meta.get("nominal_length", task.bucket)
        depth_facet = task.meta.get("depth")
        est_tokens = task.meta.get("estimated_prompt_tokens")

        if completion.error is not None:
            return Grade(
                score=0.0,
                passed=False,
                reason=f"completion error: {completion.error}",
                rules=[{"text": "no completion error", "passed": False}],
                detail={
                    "length_bucket": length_bucket,
                    "estimated_prompt_tokens": est_tokens,
                    "needles": [],
                    "excerpt": None,
                    "format_miss": False,
                    "facets": {"type": t_type, "length": length_bucket, "depth": depth_facet},
                },
            )

        raw_val, found = parse_answer_line(completion.text)
        format_miss = not found
        if not found:
            lines = [ln.strip() for ln in completion.text.splitlines() if ln.strip()]
            raw_val = lines[-1] if lines else ""

        expected = str(task.meta.get("expected", ""))
        recipe = task.meta.get("recipe")
        needle_offsets: list[dict[str, Any]] = []
        user_lines: list[str] = []
        if isinstance(recipe, dict):
            msgs, needle_offsets = render_messages(recipe)
            user_lines = msgs[1]["content"].splitlines()

        needle_results: list[dict[str, Any]] = []
        first_mismatch_line: int | None = None
        first_mismatch_id: str | None = None

        if t_type == "multi_needle":
            expected_pairs = [p.strip() for p in expected.split(";") if "=" in p]
            got_map = _parse_multi_needle_pairs(raw_val or "")
            matched = 0
            for idx, exp_pair in enumerate(expected_pairs):
                k_raw, v_raw = exp_pair.split("=", 1)
                k_norm = normalize_text(k_raw)
                v_norm = normalize_text(v_raw)
                got_v = got_map.get(k_norm)
                m_kind = "exact" if (got_v is not None and got_v == v_norm) else "mismatch"
                if m_kind != "mismatch":
                    matched += 1
                off = needle_offsets[idx] if idx < len(needle_offsets) else {}
                nid = str(off.get("id", f"n{idx + 1}"))
                if m_kind == "mismatch" and first_mismatch_line is None:
                    first_mismatch_line = off.get("line_idx")
                    first_mismatch_id = nid
                needle_results.append(
                    {
                        "id": nid,
                        "depth": off.get("depth"),
                        "token_offset": off.get("token_offset", 0),
                        "char_offset": off.get("char_offset", 0),
                        "expected": exp_pair,
                        "answer": f"{k_raw.strip()}={got_v}" if got_v is not None else None,
                        "match": m_kind,
                    }
                )
            score = matched / len(expected_pairs) if expected_pairs else 0.0
        else:
            m_kind = _match_value(raw_val, expected)
            score = 1.0 if m_kind != "mismatch" else 0.0
            # Pick anchor needle (latest for conflict, hop1 for multi_hop, first match for agg)
            anchor = next(
                (o for o in needle_offsets if o.get("expected")),
                needle_offsets[0] if needle_offsets else {},
            )
            nid = str(anchor.get("id", "anchor"))
            if m_kind == "mismatch":
                first_mismatch_line = anchor.get("line_idx")
                first_mismatch_id = nid
            needle_results.append(
                {
                    "id": nid,
                    "depth": anchor.get("depth", depth_facet),
                    "token_offset": anchor.get("token_offset", 0),
                    "char_offset": anchor.get("char_offset", 0),
                    "expected": expected,
                    "answer": raw_val,
                    "match": m_kind,
                }
            )

        # Build ±6-line excerpt around first mismatched needle, else anchor
        excerpt = None
        if user_lines and needle_offsets:
            target_line = first_mismatch_line
            target_id = first_mismatch_id
            if target_line is None:
                anchor = needle_offsets[0]
                target_line = anchor.get("line_idx", 0)
                target_id = str(anchor.get("id", "anchor"))
            lo = max(0, int(target_line) - 6)
            hi = min(len(user_lines), int(target_line) + 7)
            excerpt = {
                "needle_id": target_id,
                "line_start": lo + 1,
                "lines": user_lines[lo:hi],
            }

        return Grade(
            score=score,
            passed=score == 1.0,
            reason=f"score={score:.2f}",
            rules=[{"text": "matches ground truth", "passed": score == 1.0}],
            detail={
                "length_bucket": length_bucket,
                "estimated_prompt_tokens": est_tokens,
                "needles": needle_results,
                "excerpt": excerpt,
                "format_miss": format_miss,
                "facets": {
                    "type": t_type,
                    "length": length_bucket,
                    "depth": depth_facet,
                },
            },
        )
    except Exception as exc:  # pragma: no cover - defensive guard
        return Grade(
            score=0.0,
            passed=False,
            reason=f"grader_internal:{type(exc).__name__}",
            detail={"grader_exception": str(exc)},
        )
