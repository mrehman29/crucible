"""Deterministic lazy haystack renderer for s3_longctx (lru-cached)."""

from __future__ import annotations

import functools
import json
import random
from typing import Any

from s3_longctx.filler import FINE_TUNE_SENTENCE, render_filler_paragraph
from s3_longctx.tokens import TokenCalibration, estimate_text_tokens_float
from s3_longctx.world import World, build_world

SYSTEM_PROMPT = (
    "You are a careful reading assistant. Answer based only on the provided documents. "
    "End with a single line: ANSWER: <value>."
)

_GENRES = ("wiki", "meetings", "logs")


@functools.lru_cache(maxsize=16)
def _cached_world(world_seed: int) -> World:
    return build_world(world_seed)


def _choose_genre(rng: random.Random, filler_mix: dict[str, float]) -> str:
    r = rng.random()
    acc = 0.0
    for g in _GENRES:
        acc += float(filler_mix.get(g, 0.0))
        if r <= acc:
            return g
    return "wiki"


def render_haystack_text(recipe: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """Render the full user prompt text and needle offset metadata from `recipe`."""
    world = _cached_world(int(recipe["world_seed"]))
    n_paras = int(recipe["n_paras"])
    n_docs = int(recipe["n_docs"])
    filler_mix: dict[str, float] = dict(recipe["filler_mix"])
    needles: list[dict[str, Any]] = list(recipe["needles"])
    question = str(recipe["question"])
    task_stmt = str(recipe["task_statement"])
    fine_tune_sentences = int(recipe.get("fine_tune_sentences", 0))
    cal = TokenCalibration.from_option(recipe.get("calibration"))

    # Map paragraph index -> needle(s) placed at that index
    by_idx: dict[int, list[dict[str, Any]]] = {}
    for nd in needles:
        idx = max(0, min(n_paras - 1, int(nd["para_idx"])))
        by_idx.setdefault(idx, []).append(nd)

    rng = random.Random(f"s3_render|{recipe['recipe_seed']}")
    paras_per_doc = max(1, n_paras // max(1, n_docs))
    doc_titles = ("Internal Wiki", "Team Meeting Notes", "Operations Log")

    lines: list[str] = [f"Task: {task_stmt}", ""]
    running_chars = sum(len(ln) + 1 for ln in lines)
    running_tokens = sum(estimate_text_tokens_float(ln, cal) for ln in lines)
    needle_offsets: list[dict[str, Any]] = []
    cur_doc = -1

    for p_idx in range(n_paras):
        doc_idx = min(n_docs - 1, p_idx // paras_per_doc)
        if doc_idx != cur_doc:
            cur_doc = doc_idx
            genre_hint = doc_titles[doc_idx % len(doc_titles)]
            hdr = f"=== DOCUMENT {doc_idx + 1}: {genre_hint} #{doc_idx + 1} ==="
            lines.append(hdr)
            running_chars += len(hdr) + 1
            running_tokens += estimate_text_tokens_float(hdr, cal)

        if p_idx in by_idx:
            for nd in by_idx[p_idx]:
                txt = str(nd["text"])
                lines.append(txt)
                needle_offsets.append(
                    {
                        "id": nd["id"],
                        "depth": nd["depth"],
                        "char_offset": running_chars,
                        "token_offset": round(running_tokens),
                        "expected": nd.get("expected", ""),
                        "line_idx": len(lines) - 1,
                    }
                )
                running_chars += len(txt) + 1
                running_tokens += estimate_text_tokens_float(txt, cal)
        else:
            genre = _choose_genre(rng, filler_mix)
            para = render_filler_paragraph(rng, world, genre, doc_idx, p_idx)
            lines.append(para)
            running_chars += len(para) + 1
            running_tokens += estimate_text_tokens_float(para, cal)

    if fine_tune_sentences > 0:
        ft = " ".join([FINE_TUNE_SENTENCE] * fine_tune_sentences)
        lines.append(ft)

    lines.append("")
    lines.append(f"Question: {question}")
    lines.append("End with a single final line: ANSWER: <value>")
    return "\n".join(lines), needle_offsets


@functools.lru_cache(maxsize=4)
def render_cached(recipe_json: str) -> tuple[str, tuple[dict[str, Any], ...]]:
    """LRU-cached rendering keyed by canonical recipe JSON."""
    recipe = json.loads(recipe_json)
    text, offsets = render_haystack_text(recipe)
    return text, tuple(offsets)


def render_messages(recipe: dict[str, Any]) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    """Return (messages, needle_offsets) for an S3 recipe."""
    recipe_json = json.dumps(recipe, sort_keys=True)
    user_text, offsets = render_cached(recipe_json)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_text},
    ]
    return messages, list(offsets)
