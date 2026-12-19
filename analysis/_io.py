"""Atomic analysis artifact writes."""

from __future__ import annotations

import json
import os
import tempfile
from contextlib import suppress
from pathlib import Path


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write bytes through a unique, fsynced sibling before replacing the target."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(name)
        raise


def atomic_write_text(path: Path, text: str) -> None:
    """Write text through a unique, fsynced sibling before replacing the target."""
    atomic_write_bytes(path, text.encode("utf-8"))


def strict_json_text(data: object) -> str:
    """Encode before publication, refusing nonfinite analysis output."""
    from .load import AnalysisError

    try:
        return json.dumps(data, indent=2, sort_keys=False, allow_nan=False) + "\n"
    except (ValueError, OverflowError, RecursionError) as exc:
        raise AnalysisError("analysis output is not representable as strict JSON") from exc


def atomic_write_json(path: Path, data: object) -> None:
    atomic_write_text(path, strict_json_text(data))
