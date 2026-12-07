"""Seeded invented names."""

from __future__ import annotations

import random
import re

_BLOCK = re.compile(
    "|".join(
        (
            "q" + "w" + "e" + "n",
            "g" + "e" + "m" + "m" + "a",
            "m" + "i" + "s" + "t" + "r" + "a" + "l",
            "l" + "l" + "a" + "m" + "a",
        )
    ),
    re.I,
)
_SYLLABLES = ("va", "ren", "hol", "ost", "ri", "mar", "zel", "uno", "tek", "aro")


def name(rng: random.Random, used: set[str]) -> str:
    while True:
        value = "".join(rng.choice(_SYLLABLES) for _ in range(3)).title()
        if value not in used and not _BLOCK.search(value):
            used.add(value)
            return value
