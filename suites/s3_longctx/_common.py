"""Shared deterministic helpers for s3_longctx."""

from __future__ import annotations

import random
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Any

SHARED_OPTION_KEYS = frozenset({"n_tasks", "max_tokens_budget", "allow_overflow"})

_ANSWER_LINE_RE = re.compile(
    r"^\s*(?:\*\*|`)?\s*ANSWER\s*:\s*(.+?)\s*(?:\*\*|`)?\s*$",
    re.IGNORECASE,
)


def derived_rng(suite_name: str, gen_version: int, seed: int, *parts: Any) -> random.Random:
    """Create a deterministic per-cell RNG independent of PYTHONHASHSEED."""
    key = f"{suite_name}|v{gen_version}|{seed}|" + "|".join(map(str, parts))
    return random.Random(key)


def normalize_text(text: str) -> str:
    """Normalize text for exact comparison: NFKC, casefold, collapse spaces, strip trailing dot."""
    s = unicodedata.normalize("NFKC", text).casefold().strip()
    s = re.sub(r"\s+", " ", s)
    return s.rstrip(".")


def parse_numeric(text: str) -> Decimal | None:
    """Parse an integer, decimal, currency, or percentage string into Decimal."""
    s = unicodedata.normalize("NFKC", text).strip()
    if not s:
        return None
    s = s.replace(",", "").replace("$", "").replace("€", "").replace("£", "").strip()
    is_pct = s.endswith("%")
    if is_pct:
        s = s[:-1].strip()
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def parse_answer_line(text: str) -> tuple[str | None, bool]:
    """Return (extracted_value, True) from the last ANSWER: line, else (None, False)."""
    last_val: str | None = None
    for line in text.splitlines():
        m = _ANSWER_LINE_RE.match(line)
        if m:
            last_val = m.group(1).strip()
    if last_val is not None:
        return last_val, True
    return None, False


def validate_unknown_options(
    options: dict[str, Any], allowed: frozenset[str], suite_name: str
) -> None:
    """Raise ValueError if `options` contains unknown keys."""
    unknown = sorted(set(options) - allowed - SHARED_OPTION_KEYS)
    if unknown:
        raise ValueError(f"{suite_name}: unknown option(s): {', '.join(unknown)}")
