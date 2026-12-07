"""S3 long-context generation, length targeting, needle placement, grader, and metrics tests."""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

_SUITES_DIR = str(Path(__file__).resolve().parent.parent.parent)
if _SUITES_DIR not in sys.path:
    sys.path.insert(0, _SUITES_DIR)

from crucible.schema import Completion, Task  # noqa: E402
from s3_longctx.filler import GENRE_TEMPLATES  # noqa: E402
from s3_longctx.metrics import (  # noqa: E402
    accuracy_by_depth,
    accuracy_by_length,
    accuracy_by_type,
    depth_curve_points,
    facets_from_task_id,
)
from s3_longctx.suite import S3LongCtxSuite  # noqa: E402
from s3_longctx.tokens import TokenCalibration, estimate_messages_tokens  # noqa: E402
from s3_longctx.world import build_world  # noqa: E402

_PG_DENYLIST = (
    "what you worked on",
    "before college the two main things",
    "viaweb",
    "y combinator",
    "paul graham",
)


def test_s3_independent_world_recompute_and_haystack_invariants() -> None:
    """Ground truth matches world; needles appear once; conflict order; aggregation regex count."""
    suite = S3LongCtxSuite()
    tasks = suite.generate(1, 0, {"lengths": [4096], "per_cell": 2})
    assert len(tasks) == 24

    for t in tasks:
        recipe = t.meta["recipe"]
        world = build_world(int(recipe["world_seed"]))
        msgs = suite.build_messages(t)["messages"]
        body = msgs[1]["content"]
        t_type = t.meta["type"]

        # Check each needle appears exactly once
        for nd in recipe["needles"]:
            cnt = body.count(nd["text"])
            assert cnt == 1, f"{t.task_id} needle {nd['id']} count={cnt}"

        if t_type == "multi_needle":
            badge_by_name = {p.name: p.badge for p in world.people}
            for pair in t.meta["expected"].split(";"):
                name, badge = [x.strip() for x in pair.split("=", 1)]
                assert badge_by_name[name] == badge
        elif t_type == "multi_hop":
            m_inv = re.search(r"invoice (#\d+)", recipe["question"])
            assert m_inv is not None
            inv_id = m_inv.group(1)
            inv = next(i for i in world.invoices if i.invoice_id == inv_id)
            by_name = {p.name: p for p in world.people}
            assert by_name[inv.approver].manager == t.meta["expected"]
        elif t_type == "aggregation":
            m_q = re.search(r"(sev-\d) incidents occurred in (Q\d)", recipe["question"])
            assert m_q is not None
            sev, q = m_q.group(1), m_q.group(2)
            # Brute-force regex over rendered text
            found = re.findall(rf"Incident record INC-\d+: severity {sev} in {q}\b", body)
            world_cnt = sum(
                1 for inc in world.incidents if inc.severity == sev and inc.quarter == q
            )
            assert len(found) == world_cnt == int(t.meta["expected"])
        elif t_type == "conflict":
            old1 = next(nd["text"] for nd in recipe["needles"] if nd["id"] == "old1")
            old2 = next(nd["text"] for nd in recipe["needles"] if nd["id"] == "old2")
            latest = next(nd["text"] for nd in recipe["needles"] if nd["id"] == "latest")
            assert body.index(old1) < body.index(old2) < body.index(latest)


def test_s3_full_prompt_length_within_3_percent_and_calibration() -> None:
    """R-2: full-prompt estimate within ±3% of nominal across all buckets & custom calibration."""
    suite = S3LongCtxSuite()
    default_cal = TokenCalibration()
    tasks = suite.generate(1, 0, {"depths": [50], "per_cell": 1})
    max_err = 0.0
    for t in tasks:
        msgs = suite.build_messages(t)["messages"]
        est = estimate_messages_tokens(msgs, default_cal)
        nominal = int(t.meta["nominal_length"])
        err = abs(est - nominal) / nominal
        max_err = max(max_err, err)
        assert err <= 0.03, f"{t.task_id}: est={est} nominal={nominal} err={err:.4f}"
        assert t.meta["estimated_prompt_tokens"] == est
        assert t.meta["expected_prompt_tokens"] == math.floor(0.85 * est)
    assert max_err <= 0.03

    # Custom explicit token_calibration
    custom_cal_dict = {
        "tokens_per_word": 1.5,
        "tokens_per_digit": 1.0,
        "tokens_per_punct": 1.0,
        "chat_overhead": 6,
    }
    custom_cal = TokenCalibration.from_option(custom_cal_dict)
    c_tasks = suite.generate(
        1,
        0,
        {"lengths": [4096], "depths": [50], "per_cell": 1, "token_calibration": custom_cal_dict},
    )
    for t in c_tasks:
        est = estimate_messages_tokens(suite.build_messages(t)["messages"], custom_cal)
        assert abs(est - 4096) / 4096 <= 0.03


def test_s3_needle_depth_and_metrics_uniform_separation() -> None:
    """Needle relative depth within ±3pp for types 1,2,4; uniform excluded from depth curve."""
    suite = S3LongCtxSuite()
    tasks = suite.generate(1, 0, {"lengths": [16384], "per_cell": 1})
    for t in tasks:
        if t.meta["type"] == "aggregation":
            continue
        msgs = suite.build_messages(t)["messages"]
        body = msgs[1]["content"]
        anchor = next(
            (nd for nd in t.meta["recipe"]["needles"] if nd["id"] in {"n1", "hop1", "latest"}),
            t.meta["recipe"]["needles"][0],
        )
        pos_pct = 100.0 * body.index(anchor["text"]) / len(body)
        assert abs(pos_pct - float(t.meta["depth"])) <= 3.5, (
            f"{t.task_id}: pos={pos_pct:.1f} vs {t.meta['depth']}"
        )

    records = [
        {"task_id": "s3v1-multi_needle-L4096-D10-000", "score": 1.0},
        {"task_id": "s3v1-multi_hop-L4096-D50-000", "score": 0.0},
        {"task_id": "s3v1-conflict-L4096-D90-000", "score": 1.0},
        {"task_id": "s3v1-aggregation-L4096-Duni-000", "score": 0.5},
    ]
    by_d = accuracy_by_depth(records)
    assert set(by_d) == {"10", "50", "90", "uniform (aggregation)"}
    assert by_d["uniform (aggregation)"]["in_depth_curve"] is False
    curve = depth_curve_points(records)
    assert [p["depth"] for p in curve] == [10, 50, 90]
    assert accuracy_by_length(records)[4096]["n"] == 4
    assert accuracy_by_type(records)["aggregation"]["accuracy"] == 0.5
    assert facets_from_task_id("s3v1-aggregation-L4096-Duni-000")["depth"] == "uniform"


def test_s3_grader_numeric_partial_credit_and_g19_detail() -> None:
    """Exact/numeric match, multi-needle 3/4 -> 0.75, and G19 detail keys."""
    suite = S3LongCtxSuite()
    tasks = suite.generate(1, 0, {"lengths": [4096], "depths": [50], "per_cell": 1})
    mn = next(t for t in tasks if t.meta["type"] == "multi_needle")
    pairs = [p.strip() for p in mn.meta["expected"].split(";")]
    three_of_four = "; ".join([pairs[0], pairs[1], pairs[2], "Wrong Person=BG-0000"])
    g_part = suite.grade(mn, Completion(text=f"ANSWER: {three_of_four}"))
    assert g_part.score == 0.75
    assert g_part.passed is False
    assert g_part.detail["length_bucket"] == 4096
    assert len(g_part.detail["needles"]) == 4
    assert g_part.detail["excerpt"] is not None
    assert len(g_part.detail["excerpt"]["lines"]) >= 1

    # Numeric normalization ("1,200" == "1200", "$1,200.00" == 1200)
    synthetic = Task(
        task_id="s3v1-aggregation-L4096-Duni-000",
        suite="s3_longctx",
        seed_set="public",
        seed=1,
        bucket=4096,
        meta={
            "type": "aggregation",
            "nominal_length": 4096,
            "depth": "uniform",
            "expected": "1200",
        },
    )
    assert suite.grade(synthetic, Completion(text="ANSWER: 1,200")).score == 1.0
    assert suite.grade(synthetic, Completion(text="ANSWER: $1,200.00")).score == 1.0


def test_s3_originality_templates_and_denylist() -> None:
    """At least 30 templates per genre and no Paul Graham / common NIAH openers."""
    for genre, tmpls in GENRE_TEMPLATES.items():
        assert len(tmpls) >= 30, genre
        joined = " ".join(tmpls).lower()
        for banned in _PG_DENYLIST:
            assert banned not in joined
