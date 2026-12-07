"""Tool catalog and schemas."""

from __future__ import annotations

import random
from typing import Any

TOOLS: dict[str, dict[str, Any]] = {
    "find_user": {
        "type": "object",
        "properties": {"name": {"type": "string"}},
        "required": ["name"],
        "additionalProperties": False,
    },
    "list_orders": {
        "type": "object",
        "properties": {"user_id": {"type": "string"}},
        "required": ["user_id"],
        "additionalProperties": False,
    },
    "refund_order": {
        "type": "object",
        "properties": {"order_id": {"type": "string"}},
        "required": ["order_id"],
        "additionalProperties": False,
    },
    "get_product": {
        "type": "object",
        "properties": {"product_id": {"type": "string"}},
        "required": ["product_id"],
        "additionalProperties": False,
    },
    "weather_now": {
        "type": "object",
        "properties": {
            "city": {"type": "string"},
            "unit": {"type": "string", "enum": ["c", "f"], "default": "c"},
        },
        "required": ["city"],
        "additionalProperties": False,
    },
    "schedule_lookup": {
        "type": "object",
        "properties": {"date": {"type": "string", "format": "date"}},
        "required": ["date"],
        "additionalProperties": False,
    },
    "temperature_convert": {
        "type": "object",
        "properties": {
            "value": {"type": "number"},
            "from_unit": {"type": "string", "enum": ["c", "f"]},
            "to_unit": {"type": "string", "enum": ["c", "f"]},
        },
        "required": ["value", "from_unit", "to_unit"],
        "additionalProperties": False,
    },
}


def catalog_names(seed: int | str, count: int = 20) -> list[str]:
    if not 15 <= count <= 30:
        raise ValueError("distractor count must be between 15 and 30")
    rng = random.Random(f"catalog:{seed}")
    names = [f"lookup_{i:02d}_{rng.randrange(1000):03d}" for i in range(count)]
    for tool_name in names:
        TOOLS.setdefault(
            tool_name,
            {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
                "additionalProperties": False,
            },
        )
    return [
        "find_user",
        "list_orders",
        "refund_order",
        "get_product",
        "weather_now",
        "schedule_lookup",
        "temperature_convert",
        *names,
    ]


def schemas(names: list[str]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": "Use this tool when it matches the request.",
                "parameters": TOOLS[name],
            },
        }
        for name in names
        if name in TOOLS
    ]
