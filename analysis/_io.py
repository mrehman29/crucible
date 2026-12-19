"""Atomic analysis artifact writes."""

from __future__ import annotations

import json
import os
import stat
import tempfile
from contextlib import suppress
from pathlib import Path

from .load import AnalysisError


class ArtifactDestinationError(AnalysisError):
    """Static occupied analysis destination refusal (not atomic multiwrite safety)."""


def preflight_artifact_destinations(directory: Path, study: str, run_id: str | None) -> None:
    command = f"crucible analyze --study {study}"
    if run_id is not None:
        command += f" --run-id {run_id}"
    command += " --force"
    for name in (
        "summary.json",
        "leaderboard.md",
        "hypotheses.md",
        "surprises.md",
        "charts/manifest.json",
    ):
        try:
            mode = (directory / name).lstat().st_mode
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise ArtifactDestinationError(
                f"Cannot inspect analysis destination {name}; re-run `{command}`"
            ) from exc
        if not (stat.S_ISREG(mode) or stat.S_ISLNK(mode)):
            raise ArtifactDestinationError(
                f"Analysis destination {name} is not a regular file; re-run `{command}`"
            )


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
