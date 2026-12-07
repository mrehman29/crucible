"""Restricted, strict JSON Schema validator for S5 emitted schemas (GAP-12)."""

from __future__ import annotations

import re
from typing import Any

SUPPORTED_KEYWORDS = frozenset(
    {
        "type",
        "properties",
        "required",
        "additionalProperties",
        "enum",
        "items",
        "minItems",
        "minimum",
        "format",
    }
)

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class UnsupportedKeyword(ValueError):
    """Raised when a schema uses a JSON Schema keyword outside SUPPORTED_KEYWORDS."""


def assert_supported(schema: dict[str, Any], path: str = "$") -> None:
    """Recursively verify that `schema` uses only SUPPORTED_KEYWORDS."""
    if not isinstance(schema, dict):
        raise UnsupportedKeyword(f"{path}: schema must be a dict")
    for key in schema:
        if key not in SUPPORTED_KEYWORDS:
            raise UnsupportedKeyword(f"{path}: unsupported JSON Schema keyword {key!r}")
    if "properties" in schema and isinstance(schema["properties"], dict):
        for prop, sub in schema["properties"].items():
            assert_supported(sub, f"{path}.properties.{prop}")
    if "items" in schema and isinstance(schema["items"], dict):
        assert_supported(schema["items"], f"{path}.items")


def _check_type(val: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(val, dict)
    if expected == "array":
        return isinstance(val, list)
    if expected == "string":
        return isinstance(val, str)
    if expected == "integer":
        return isinstance(val, int) and not isinstance(val, bool)
    if expected == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if expected == "boolean":
        return isinstance(val, bool)
    raise UnsupportedKeyword(f"unsupported type {expected!r}")


def validate(instance: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """Validate `instance` against `schema`, returning a list of error strings."""
    assert_supported(schema, path)
    errors: list[str] = []

    if "type" in schema:
        t = str(schema["type"])
        if not _check_type(instance, t):
            errors.append(f"{path}: expected type {t}, got {type(instance).__name__}")
            return errors

    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} not in enum {schema['enum']!r}")

    if (
        "minimum" in schema
        and isinstance(instance, (int, float))
        and not isinstance(instance, bool)
    ):
        mn = schema["minimum"]
        if instance < mn:
            errors.append(f"{path}: {instance} < minimum {mn}")

    if "format" in schema:
        fmt = schema["format"]
        if fmt != "date":
            raise UnsupportedKeyword(f"{path}: unsupported format {fmt!r}")
        if not isinstance(instance, str) or not _DATE_RE.match(instance):
            errors.append(f"{path}: invalid date format (expected YYYY-MM-DD)")

    if isinstance(instance, dict):
        props: dict[str, Any] = schema.get("properties", {})
        for req in schema.get("required", []):
            if req not in instance:
                errors.append(f"{path}: missing required property {req!r}")
        if schema.get("additionalProperties") is False:
            for k in instance:
                if k not in props:
                    errors.append(f"{path}: unexpected additional property {k!r}")
        for k, sub_schema in props.items():
            if k in instance:
                errors.extend(validate(instance[k], sub_schema, f"{path}.{k}"))

    if isinstance(instance, list):
        if "minItems" in schema:
            mi = int(schema["minItems"])
            if len(instance) < mi:
                errors.append(f"{path}: array length {len(instance)} < minItems {mi}")
        if "items" in schema:
            item_schema = schema["items"]
            for idx, elem in enumerate(instance):
                errors.extend(validate(elem, item_schema, f"{path}[{idx}]"))

    return errors
