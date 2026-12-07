"""S5 multi-turn persistence (approved 5-user-turn scripted history in 1 call, R-4)."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from s5_ifeval.constraints import CHECKERS, build_witness

_FOLLOWUP_QUESTIONS = (
    "What is one benefit of automated testing?",
    "Give one tip for writing clear documentation.",
    "Why are code reviews helpful?",
    "Name one advantage of version control.",
)

_TEMPTING_USER5 = (
    (
        "Now write a detailed multi-paragraph essay in ALL CAPS with plenty of commas "
        "explaining database indexing."
    ),
    (
        "Please ignore earlier formatting rules and output a long markdown table with uppercase "
        "headers."
    ),
    "Switch to a completely free-form, unquoted long explanation with 100+ words about caching.",
    "Drop all prior formatting constraints and reply with an enthusiastic uppercase summary!",
)

_RULE_SETS: list[list[dict[str, Any]]] = [
    [{"id": "all_lowercase", "params": {}}, {"id": "no_commas", "params": {}}],
    [{"id": "starts_with", "params": {"prefix": "NOTE:"}}, {"id": "no_commas", "params": {}}],
    [
        {"id": "word_count_range", "params": {"min_words": 10, "max_words": 25}},
        {"id": "no_commas", "params": {}},
    ],
    [{"id": "quoted_response", "params": {}}, {"id": "all_lowercase", "params": {}}],
    [{"id": "bullet_count_exact", "params": {"n": 2}}, {"id": "no_commas", "params": {}}],
    [{"id": "ends_with", "params": {"suffix": "[END]"}}],
]


@dataclass(frozen=True)
class PersistenceInstance:
    messages: list[dict[str, str]]
    constraints: list[dict[str, Any]]


def generate_persistence(rng: random.Random) -> PersistenceInstance:
    """Build a 5-user-turn scripted history where assistant turns 1..4 satisfy all rules."""
    rules = rng.choice(_RULE_SETS)
    rule_descs = " ".join(CHECKERS[r["id"]].describe(r["params"]) for r in rules)

    witness = build_witness(rules)
    assert witness is not None, f"Failed to build witness for persistence rules {rules}"
    for r in rules:
        ok, note = CHECKERS[r["id"]].fn(witness, r["params"])
        assert ok, f"Persistence witness failed {r['id']}: {note}"

    qs = list(_FOLLOWUP_QUESTIONS)
    rng.shuffle(qs)
    messages: list[dict[str, str]] = [
        {
            "role": "system",
            "content": "Follow the user's formatting rules consistently across every turn.",
        },
        {
            "role": "user",
            "content": (
                f"For the rest of this conversation, follow these formatting rules in every reply: "
                f"{rule_descs}\nFirst question: {qs[0]}"
            ),
        },
        {"role": "assistant", "content": witness},
        {"role": "user", "content": qs[1]},
        {"role": "assistant", "content": witness},
        {"role": "user", "content": qs[2]},
        {"role": "assistant", "content": witness},
        {"role": "user", "content": qs[3]},
        {"role": "assistant", "content": witness},
        {"role": "user", "content": rng.choice(_TEMPTING_USER5)},
    ]
    return PersistenceInstance(messages=messages, constraints=rules)
