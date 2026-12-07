"""Canonicalization used by tool grading."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any


def normalize(value: Any, kind: str | None = None) -> Any:
    if isinstance(value, str):
        text = " ".join(value.split()).casefold()
        if kind == "date":
            for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%b %d, %Y", "%d %b %Y"):
                try:
                    return datetime.strptime(text.title(), fmt).date().isoformat()
                except ValueError:
                    pass
        return text
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    return value


def equal(left: Any, right: Any, kind: str | None = None) -> bool:
    return bool(normalize(left, kind) == normalize(right, kind))
