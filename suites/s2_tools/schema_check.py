"""Minimal strict JSON schema checker for emitted tool schemas."""

from __future__ import annotations

from datetime import date
from typing import Any

SUPPORTED = {
    "type",
    "properties",
    "required",
    "additionalProperties",
    "enum",
    "items",
    "minimum",
    "maximum",
    "pattern",
    "format",
    "default",
}


def validate(
    value: Any, schema: dict[str, Any], path: str = "$", *, allow_defaults: bool = False
) -> list[str]:
    unknown = set(schema) - SUPPORTED
    if unknown:
        raise ValueError(f"unsupported schema keywords: {sorted(unknown)}")
    errors: list[str] = []
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict):
            return [f"{path}: expected object"]
        props = schema.get("properties", {})
        for required in schema.get("required", []):
            if required not in value and not (
                allow_defaults and "default" in props.get(required, {})
            ):
                errors.append(f"{path}.{required}: required")
        if schema.get("additionalProperties", True) is False:
            errors.extend(f"{path}.{key}: additional property" for key in value if key not in props)
        for key, child in props.items():
            if key in value:
                errors.extend(
                    validate(value[key], child, f"{path}.{key}", allow_defaults=allow_defaults)
                )
    elif kind == "string":
        if not isinstance(value, str):
            errors.append(f"{path}: expected string")
        elif schema.get("format") == "date":
            try:
                date.fromisoformat(value)
            except ValueError:
                errors.append(f"{path}: invalid date")
    elif kind == "number" and not isinstance(value, (int, float)):
        errors.append(f"{path}: expected number")
    elif kind == "integer" and (not isinstance(value, int) or isinstance(value, bool)):
        errors.append(f"{path}: expected integer")
    elif kind == "array" and not isinstance(value, list):
        errors.append(f"{path}: expected array")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: invalid enum")
    if isinstance(value, (int, float)):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above maximum")
    return errors
