"""S3 task recipe generator with exact ±3% full-prompt length targeting."""

from __future__ import annotations

import math
import random
from typing import Any

from s3_longctx._common import derived_rng
from s3_longctx.filler import FINE_TUNE_SENTENCE
from s3_longctx.render import render_messages
from s3_longctx.tokens import TokenCalibration, estimate_messages_tokens, estimate_text_tokens
from s3_longctx.world import World, build_world

_FT_TOKENS = 14.0  # approximate; adjusted dynamically in loop


def _build_needles_and_question(
    t_type: str,
    depth: int,
    world: World,
    rng: random.Random,
) -> tuple[str, str, str, list[dict[str, Any]]]:
    """Return (task_statement, question, expected_answer, needle_specs_with_rel_pos)."""
    if t_type == "multi_needle":
        chosen = rng.sample(world.people, 4)
        # Anchor at `depth`, others spaced >= 15% apart
        rel_positions = [
            depth / 100.0,
            ((depth + 20) % 90 + 5) / 100.0,
            ((depth + 45) % 90 + 5) / 100.0,
            ((depth + 70) % 90 + 5) / 100.0,
        ]
        needles = []
        for i, (p, rel) in enumerate(zip(chosen, rel_positions, strict=True)):
            needles.append(
                {
                    "id": f"n{i + 1}",
                    "depth": depth if i == 0 else round(rel * 100),
                    "rel_pos": rel,
                    "text": f"Security badge assignment: {p.name} holds badge code {p.badge}.",
                    "expected": f"{p.name}={p.badge}",
                }
            )
        names_str = ", ".join(p.name for p in chosen)
        expected = "; ".join(f"{p.name}={p.badge}" for p in chosen)
        task_stmt = "Find the assigned security badge codes for four named employees."
        question = (
            f"What are the security badge codes for {names_str}? "
            "Format your answer as: "
            "<name1>=<code>; <name2>=<code>; <name3>=<code>; <name4>=<code>."
        )
        return task_stmt, question, expected, needles

    if t_type == "multi_hop":
        by_name = {p.name: p for p in world.people}
        eligible_invs = [inv for inv in world.invoices if by_name[inv.approver].manager is not None]
        inv = rng.choice(eligible_invs)
        approver = by_name[inv.approver]
        assert approver.manager is not None
        mgr = approver.manager

        rel1 = depth / 100.0
        rel2 = ((depth + 35) % 88 + 6) / 100.0
        needles = [
            {
                "id": "hop1",
                "depth": depth,
                "rel_pos": rel1,
                "text": (
                    f"Invoice approval log: invoice {inv.invoice_id} for ${inv.amount} "
                    f"was approved by {inv.approver}."
                ),
                "expected": inv.approver,
            },
            {
                "id": "hop2",
                "depth": round(rel2 * 100),
                "rel_pos": rel2,
                "text": f"Reporting directory: {inv.approver} reports directly to manager {mgr}.",
                "expected": mgr,
            },
        ]
        # Add 3 distractor invoices with near-identical IDs
        distractors = [x for x in world.invoices if x.invoice_id != inv.invoice_id][:3]
        for j, d_inv in enumerate(distractors):
            d_rel = ((depth + 15 + j * 22) % 88 + 6) / 100.0
            needles.append(
                {
                    "id": f"dist{j + 1}",
                    "depth": round(d_rel * 100),
                    "rel_pos": d_rel,
                    "text": (
                        f"Invoice approval log: invoice {d_inv.invoice_id} for ${d_inv.amount} "
                        f"was approved by {d_inv.approver}."
                    ),
                    "expected": "",
                }
            )
        task_stmt = "Trace the invoice approver and their direct manager."
        question = f"Who manages the person who approved invoice {inv.invoice_id}?"
        return task_stmt, question, mgr, needles

    if t_type == "aggregation":
        target_sev = rng.choice(("sev-1", "sev-2"))
        target_q = rng.choice(("Q1", "Q2", "Q3", "Q4"))
        matches = [
            inc for inc in world.incidents if inc.severity == target_sev and inc.quarter == target_q
        ]
        needles = []
        n_inc = len(world.incidents)
        for i, inc in enumerate(world.incidents):
            rel = (i + 0.5) / n_inc
            needles.append(
                {
                    "id": f"inc{i + 1}",
                    "depth": "uniform",
                    "rel_pos": rel,
                    "text": (
                        f"Incident record {inc.incident_id}: severity {inc.severity} "
                        f"in {inc.quarter} on {inc.service}."
                    ),
                    "expected": inc.incident_id
                    if (inc.severity == target_sev and inc.quarter == target_q)
                    else "",
                }
            )
        task_stmt = "Count matching operational incidents across all documents."
        question = (
            f"How many {target_sev} incidents occurred in {target_q}? Reply with the integer count."
        )
        return task_stmt, question, str(len(matches)), needles

    # conflict
    team, initial_reg = rng.choice(world.team_regions)
    other_regs = [
        r
        for r in ("us-east", "us-west", "eu-central", "ap-south", "ca-central")
        if r != initial_reg
    ]
    r_mid, r_final = rng.sample(other_regs, 2)
    rel_final = depth / 100.0
    rel_old1 = max(0.02, rel_final - 0.30) if rel_final > 0.35 else max(0.01, rel_final * 0.25)
    rel_old2 = (
        max(rel_old1 + 0.02, rel_final - 0.12)
        if rel_final > 0.20
        else max(rel_old1 + 0.01, rel_final * 0.6)
    )
    needles = [
        {
            "id": "old1",
            "depth": round(rel_old1 * 100),
            "rel_pos": rel_old1,
            "text": (
                f"Regional routing (2026-01-10): the primary region for team {team} "
                f"is {initial_reg}."
            ),
            "expected": "",
        },
        {
            "id": "old2",
            "depth": round(rel_old2 * 100),
            "rel_pos": rel_old2,
            "text": (
                f"Correction (2026-04-15): the primary region for team {team} "
                f"was updated to {r_mid}."
            ),
            "expected": "",
        },
        {
            "id": "latest",
            "depth": depth,
            "rel_pos": rel_final,
            "text": (
                f"Correction as of 2026-09-01: the primary region for team {team} is now {r_final}."
            ),
            "expected": r_final,
        },
    ]
    task_stmt = "Determine the most recent primary region for the specified team."
    question = f"What is the latest primary region for team {team}?"
    return task_stmt, question, r_final, needles


def _assign_para_indices(needles: list[dict[str, Any]], n_paras: int) -> list[dict[str, Any]]:
    """Assign strictly distinct paragraph indices to needles, preserving relative order."""
    used: set[int] = set()
    assigned: list[dict[str, Any]] = []
    # Sort by rel_pos so earlier conflict updates stay strictly before later ones
    for nd in sorted(needles, key=lambda x: float(x["rel_pos"])):
        p = max(0, min(n_paras - 1, round(float(nd["rel_pos"]) * (n_paras - 1))))
        while p in used and p + 1 < n_paras:
            p += 1
        while p in used and p - 1 >= 0:
            p -= 1
        used.add(p)
        assigned.append({**nd, "para_idx": p})
    return assigned


def generate_task_row(
    suite_name: str,
    gen_version: int,
    seed: int,
    t_type: str,
    nominal_length: int,
    depth: int,
    idx: int,
    *,
    filler_mix: dict[str, float],
    length_tolerance: float,
    cal: TokenCalibration,
    max_tokens_budget: int | None,
    allow_overflow: bool | None,
    task_id_idx: int | None = None,
) -> dict[str, Any]:
    """Generate one S3 task recipe hitting `nominal_length` within `length_tolerance`."""
    world_seed = int(
        derived_rng(suite_name, gen_version, seed, t_type, nominal_length, depth, idx).randint(
            1, 2**31 - 1
        )
    )
    world = build_world(world_seed)
    rng = derived_rng(suite_name, gen_version, seed, "needles", t_type, nominal_length, depth, idx)

    task_stmt, question, expected, raw_needles = _build_needles_and_question(
        t_type, depth, world, rng
    )
    n_docs = max(3, min(12, nominal_length // 4096 * 2 + 2))

    # Estimate initial n_paras (~23.5 tokens per filler paragraph on average)
    avg_para_toks = 23.5 * (cal.tokens_per_word / 1.3)
    n_paras = max(len(raw_needles) + 4, round((nominal_length - 120) / max(10.0, avg_para_toks)))
    fine_tune = 0

    for _ in range(8):
        needles = _assign_para_indices(raw_needles, n_paras)
        recipe = {
            "world_seed": world_seed,
            "recipe_seed": f"{seed}|{t_type}|{nominal_length}|{depth}|{idx}",
            "n_paras": n_paras,
            "n_docs": n_docs,
            "filler_mix": filler_mix,
            "needles": needles,
            "task_statement": task_stmt,
            "question": question,
            "fine_tune_sentences": fine_tune,
            "calibration": cal.to_dict(),
        }
        msgs, _ = render_messages(recipe)
        est = estimate_messages_tokens(msgs, cal)
        err = abs(est - nominal_length) / nominal_length
        if err <= length_tolerance:
            break
        diff = nominal_length - est
        obs_avg = max(10.0, (est - 120) / max(1, n_paras))
        if abs(diff) > obs_avg * 1.5:
            delta_paras = round(diff / obs_avg)
            if delta_paras == 0:
                delta_paras = 1 if diff > 0 else -1
            n_paras = max(len(raw_needles) + 2, n_paras + delta_paras)
        else:
            ft_tok = max(1, estimate_text_tokens(FINE_TUNE_SENTENCE, cal))
            if diff > 0:
                fine_tune += max(1, round(diff / ft_tok))
            elif fine_tune > 0:
                fine_tune = max(0, fine_tune - max(1, round(abs(diff) / ft_tok)))
            else:
                n_paras = max(len(raw_needles) + 2, n_paras - 1)

    depth_label: str | int = "uniform" if t_type == "aggregation" else depth
    depth_tag = "Duni" if t_type == "aggregation" else f"D{depth}"
    id_num = idx if task_id_idx is None else task_id_idx
    task_id = f"s3v{gen_version}-{t_type}-L{nominal_length}-{depth_tag}-{id_num:03d}"

    return {
        "task_id": task_id,
        "suite": suite_name,
        "seed_set": "public",
        "seed": seed,
        "bucket": nominal_length,
        "prompt": None,
        "meta": {
            "gen_version": gen_version,
            "type": t_type,
            "nominal_length": nominal_length,
            "depth": depth_label,
            "expected": expected,
            "estimated_prompt_tokens": est,
            "expected_prompt_tokens": math.floor(0.85 * est),
            "max_tokens_budget": max_tokens_budget,
            "allow_overflow": allow_overflow,
            "recipe": recipe,
        },
    }
