"""Answer-line and kind-aware fallback parser for S4."""

from __future__ import annotations

import re

from s4_reasoning._common import parse_answer_line

_INT_LINE_RE = re.compile(r"^\s*-?\d+(?:,\d{3})*\s*$")
_IMPOSSIBLE_RE = re.compile(
    r"^\s*(IMPOSSIBLE|NONE|NO\s+VALID\s+SCHEDULE)\s*\.?\s*$",
    re.IGNORECASE,
)


def extract_answer(
    text: str, answer_kind: str, known_names: list[str] | None = None
) -> tuple[str | None, bool]:
    """Extract (raw_value, format_miss) from completion text.

    Prefers the last `ANSWER: ...` line. Falls back to the last line matching
    `answer_kind` and sets `format_miss=True`.
    """
    val, found = parse_answer_line(text)
    if found:
        return val, False

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return None, True

    if answer_kind == "impossible":
        for ln in reversed(lines):
            m = _IMPOSSIBLE_RE.match(ln)
            if m:
                return m.group(1).upper(), True
        return None, True

    if answer_kind == "int":
        for ln in reversed(lines):
            if _INT_LINE_RE.match(ln):
                return ln, True
        return None, True

    if answer_kind == "name" and known_names:
        lower_map = {n.casefold(): n for n in known_names}
        for ln in reversed(lines):
            cleaned = ln.rstrip(".").strip().casefold()
            if cleaned in lower_map:
                return lower_map[cleaned], True
        return None, True

    if answer_kind == "list_ordered":
        for ln in reversed(lines):
            if "," in ln or "->" in ln or "→" in ln:
                return ln, True
        return None, True

    # string fallback: last non-empty line
    return lines[-1], True
