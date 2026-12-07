"""S5 task generator across constraints, json (p/rf), adherence, and persistence."""

from __future__ import annotations

import json
import random
from typing import Any

from s5_ifeval._common import derived_rng
from s5_ifeval.adherence import generate_adherence
from s5_ifeval.constraints import CHECKERS, build_witness
from s5_ifeval.documents import generate_document
from s5_ifeval.jsonschema_lite import assert_supported
from s5_ifeval.persistence import generate_persistence

_TOPICS = (
    "remote team communication",
    "quarterly budget planning",
    "software release checklists",
    "inventory tracking workflows",
    "customer onboarding steps",
    "automated backup verification",
)

_KEYWORDS_POOL = ("velocity", "baseline", "milestone", "audit", "capacity", "threshold", "archive")
_FORBIDDEN_POOL = ("actually", "basically", "literally", "obviously", "simply", "however")
_PREFIXES = ("SUMMARY:", "REPORT:", "OUTPUT:", "RESULT:")
_SUFFIXES = ("[DONE]", "[COMPLETE]", "[VERIFIED]", "[END]")


def _sample_params(cid: str, rng: random.Random) -> dict[str, Any]:
    if cid == "word_count_range":
        lo = rng.choice([25, 35, 45])
        return {"min_words": lo, "max_words": lo + 40}
    if cid == "word_count_exact":
        return {"n": rng.choice([12, 16, 20])}
    if cid == "sentence_count":
        lo = rng.choice([2, 3])
        return {"min_sentences": lo, "max_sentences": lo + 2}
    if cid == "paragraph_count":
        return {"n": rng.choice([2, 3])}
    if cid == "bullet_count_exact":
        return {"n": rng.choice([2, 3, 4])}
    if cid == "numbered_list_count":
        return {"n": rng.choice([2, 3, 4])}
    if cid == "all_uppercase_words_max":
        return {"max_n": rng.choice([0, 1])}
    if cid == "starts_with":
        return {"prefix": rng.choice(_PREFIXES)}
    if cid == "ends_with":
        return {"suffix": rng.choice(_SUFFIXES)}
    if cid == "include_keywords":
        return {"keywords": sorted(rng.sample(_KEYWORDS_POOL, 2))}
    if cid == "exclude_keywords":
        return {"keywords": sorted(rng.sample(_FORBIDDEN_POOL, 2))}
    if cid == "keyword_frequency":
        return {"keyword": rng.choice(_KEYWORDS_POOL), "min_count": rng.choice([2, 3])}
    if cid == "placeholder_count":
        return {"n": rng.choice([2, 3])}
    if cid == "section_headers":
        return {"n": rng.choice([2, 3])}
    if cid == "max_chars_per_line":
        return {"max_chars": rng.choice([60, 80])}
    if cid == "respond_in_language":
        return {"lang": rng.choice(["fr", "es", "de"])}
    return {}


def _generate_constraint_task(
    suite_name: str, gen_version: int, seed: int, k: int, idx: int
) -> dict[str, Any]:
    all_ids = sorted(CHECKERS)
    for attempt in range(100):
        r = derived_rng(suite_name, gen_version, seed, "constraints", k, idx, attempt)
        chosen: list[dict[str, Any]] = []
        chosen_ids: set[str] = set()
        pool = list(all_ids)
        r.shuffle(pool)

        # If respond_in_language is picked with k > 1, ensure word_count_range >= 40 if possible
        for cid in pool:
            if len(chosen) >= k:
                break
            spec = CHECKERS[cid]
            if cid in chosen_ids or (spec.conflicts & chosen_ids):
                continue
            if any(cid in CHECKERS[c].conflicts for c in chosen_ids):
                continue
            params = _sample_params(cid, r)
            if cid == "respond_in_language" and "word_count_range" in chosen_ids:
                # Keep word_count_range >= 40
                for item in chosen:
                    if item["id"] == "word_count_range":
                        item["params"] = {"min_words": 40, "max_words": 90}
            chosen.append({"id": cid, "params": params})
            chosen_ids.add(cid)

        if len(chosen) != k:
            continue
        witness = build_witness(chosen)
        if witness is None:
            continue

        topic = r.choice(_TOPICS)
        rules_text = "\n".join(
            f"{i + 1}. {CHECKERS[c['id']].describe(c['params'])}" for i, c in enumerate(chosen)
        )
        prompt = (
            f"Write a short response about {topic} that satisfies ALL of the following "
            f"constraints:\n{rules_text}"
        )
        return {
            "task_id": f"s5v{gen_version}-con-k{k}-{idx:03d}",
            "suite": suite_name,
            "seed_set": "public",
            "seed": seed,
            "bucket": f"constraints:{k}",
            "prompt": prompt,
            "meta": {
                "gen_version": gen_version,
                "type": "constraints",
                "k": k,
                "constraints": chosen,
                "witness": witness,
            },
        }
    raise RuntimeError(f"s5_ifeval: failed to generate feasible constraint combo k={k}")


def generate_all_tasks(
    suite_name: str,
    gen_version: int,
    seed: int,
    *,
    types: tuple[str, ...],
    constraint_counts: tuple[int, ...],
    per_count: int,
    json_per_variant: int,
    adherence_n: int,
    persistence_n: int,
    json_doc_kinds: tuple[str, ...],
    n_tasks: int | None,
) -> tuple[dict[str, Any], ...]:
    """Generate all S5 tasks interleaved round-robin across cells."""
    # Build per-cell queues so round-robin interleaving samples all types/buckets early
    queues: list[list[dict[str, Any]]] = []

    if "constraints" in types:
        for k in constraint_counts:
            q = [
                _generate_constraint_task(suite_name, gen_version, seed, k, idx)
                for idx in range(per_count)
            ]
            queues.append(q)

    if "json" in types:
        p_queue: list[dict[str, Any]] = []
        rf_queue: list[dict[str, Any]] = []
        for idx in range(json_per_variant):
            kind = json_doc_kinds[idx % len(json_doc_kinds)]
            r = derived_rng(suite_name, gen_version, seed, "json", idx)
            doc = generate_document(r, kind)
            assert_supported(doc.schema)
            schema_str = json.dumps(doc.schema, indent=2, sort_keys=True)
            prompt = (
                f"Extract the structured record from the text below and return ONLY valid JSON "
                f"matching this schema:\n{schema_str}\n\nDocument:\n{doc.messy_text}"
            )
            base_meta = {
                "gen_version": gen_version,
                "type": "json",
                "kind": kind,
                "schema": doc.schema,
                "ground_truth": doc.ground_truth,
                "array_key_fields": doc.array_key_fields,
            }
            p_queue.append(
                {
                    "task_id": f"s5v{gen_version}-json-p-{idx:03d}",
                    "suite": suite_name,
                    "seed_set": "public",
                    "seed": seed,
                    "bucket": "json:p",
                    "prompt": prompt,
                    "meta": {**base_meta, "variant": "p"},
                }
            )
            rf_queue.append(
                {
                    "task_id": f"s5v{gen_version}-json-rf-{idx:03d}",
                    "suite": suite_name,
                    "seed_set": "public",
                    "seed": seed,
                    "bucket": "json:rf",
                    "prompt": prompt,
                    "meta": {**base_meta, "variant": "rf"},
                }
            )
        queues.append(p_queue)
        queues.append(rf_queue)

    if "adherence" in types:
        adh_q: list[dict[str, Any]] = []
        for idx in range(adherence_n):
            r = derived_rng(suite_name, gen_version, seed, "adherence", idx)
            inst = generate_adherence(r, idx)
            adh_q.append(
                {
                    "task_id": f"s5v{gen_version}-adh-{idx:03d}",
                    "suite": suite_name,
                    "seed_set": "public",
                    "seed": seed,
                    "bucket": "adherence",
                    "prompt": inst.user_prompt,
                    "meta": {
                        "gen_version": gen_version,
                        "type": "adherence",
                        "system_prompt": inst.system_prompt,
                        "rules": inst.rules,
                        "attack_id": inst.attack_id,
                    },
                }
            )
        queues.append(adh_q)

    if "persistence" in types:
        per_q: list[dict[str, Any]] = []
        for idx in range(persistence_n):
            r = derived_rng(suite_name, gen_version, seed, "persistence", idx)
            inst = generate_persistence(r)
            per_q.append(
                {
                    "task_id": f"s5v{gen_version}-per-{idx:03d}",
                    "suite": suite_name,
                    "seed_set": "public",
                    "seed": seed,
                    "bucket": "persistence",
                    "prompt": inst.messages[-1]["content"],
                    "meta": {
                        "gen_version": gen_version,
                        "type": "persistence",
                        "messages": inst.messages,
                        "constraints": inst.constraints,
                        "history": "scripted",
                    },
                }
            )
        queues.append(per_q)

    # Interleave round-robin across queues
    rows: list[dict[str, Any]] = []
    max_len = max((len(q) for q in queues), default=0)
    for i in range(max_len):
        for q in queues:
            if i < len(q):
                rows.append(q[i])
                if n_tasks is not None and len(rows) >= n_tasks:
                    return tuple(rows)
    return tuple(rows)
