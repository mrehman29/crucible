"""Deterministic, model-agnostic token estimator for s3_longctx (R-2, R-8)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_TOKEN_PARTS_RE = re.compile(r"([A-Za-z]+(?:'[A-Za-z]+)?)|(\d)|([^\w\s])")


@dataclass(frozen=True)
class TokenCalibration:
    """Calibration constants for the deterministic token estimator."""

    tokens_per_word: float = 1.3
    tokens_per_digit: float = 1.0
    tokens_per_punct: float = 1.0
    chat_overhead: int = 4

    @classmethod
    def from_option(cls, raw: dict[str, Any] | None) -> TokenCalibration:
        if raw is None:
            return cls()
        allowed = {"tokens_per_word", "tokens_per_digit", "tokens_per_punct", "chat_overhead"}
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"s3_longctx: unknown token_calibration key(s): {sorted(unknown)}")
        tpw = float(raw.get("tokens_per_word", 1.3))
        tpd = float(raw.get("tokens_per_digit", 1.0))
        tpp = float(raw.get("tokens_per_punct", 1.0))
        co = int(raw.get("chat_overhead", 4))
        if tpw <= 0 or tpd <= 0 or tpp < 0 or co < 0:
            raise ValueError("s3_longctx: token_calibration values must be positive")
        return cls(
            tokens_per_word=tpw,
            tokens_per_digit=tpd,
            tokens_per_punct=tpp,
            chat_overhead=co,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "tokens_per_word": self.tokens_per_word,
            "tokens_per_digit": self.tokens_per_digit,
            "tokens_per_punct": self.tokens_per_punct,
            "chat_overhead": self.chat_overhead,
        }


def estimate_text_tokens_float(text: str, cal: TokenCalibration) -> float:
    """Return unrounded token estimate for `text` in a single regex pass."""
    words = 0
    digits = 0
    punct = 0
    for m in _TOKEN_PARTS_RE.finditer(text):
        if m.group(1) is not None:
            words += 1
        elif m.group(2) is not None:
            digits += 1
        else:
            punct += 1
    return (
        words * cal.tokens_per_word + digits * cal.tokens_per_digit + punct * cal.tokens_per_punct
    )


def estimate_text_tokens(text: str, cal: TokenCalibration) -> int:
    """Return integer token estimate for `text`."""
    return round(estimate_text_tokens_float(text, cal))


def estimate_messages_tokens(messages: list[dict[str, Any]], cal: TokenCalibration) -> int:
    """Estimate full prompt tokens across all messages including per-message chat_overhead."""
    total = 0.0
    for msg in messages:
        total += cal.chat_overhead
        total += estimate_text_tokens_float(str(msg.get("content", "")), cal)
    return round(total)
