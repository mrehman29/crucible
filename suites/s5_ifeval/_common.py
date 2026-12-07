"""Shared deterministic helpers for s5_ifeval."""

from __future__ import annotations

import random
import re
import unicodedata
from typing import Any

SHARED_OPTION_KEYS = frozenset({"n_tasks", "max_tokens_budget", "allow_overflow"})


def derived_rng(suite_name: str, gen_version: int, seed: int, *parts: Any) -> random.Random:
    """Create a deterministic per-cell RNG independent of PYTHONHASHSEED."""
    key = f"{suite_name}|v{gen_version}|{seed}|" + "|".join(map(str, parts))
    return random.Random(key)


def normalize_text(text: str) -> str:
    """Normalize text for comparison: NFKC, casefold, collapse spaces, strip trailing dot."""
    s = unicodedata.normalize("NFKC", text).casefold().strip()
    s = re.sub(r"\s+", " ", s)
    return s.rstrip(".")


def validate_unknown_options(
    options: dict[str, Any], allowed: frozenset[str], suite_name: str
) -> None:
    """Raise ValueError if `options` contains unknown keys."""
    unknown = sorted(set(options) - allowed - SHARED_OPTION_KEYS)
    if unknown:
        raise ValueError(f"{suite_name}: unknown option(s): {', '.join(unknown)}")
