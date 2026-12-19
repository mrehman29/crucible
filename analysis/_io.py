"""Atomic analysis artifact writes."""

from __future__ import annotations

import json
import os
import stat
import tempfile
from contextlib import suppress
from pathlib import Path

from crucible.security import analysis_recovery_command

from .load import AnalysisError


class ArtifactDestinationError(AnalysisError):
    """Static occupied analysis destination refusal (not atomic multiwrite safety)."""


def preflight_artifact_destinations(directory: Path, study: str, run_id: str | None) -> None:
    from .charts import CHART_IDS

    command = analysis_recovery_command(study, run_id)

    def refuse(name: str) -> None:
        raise ArtifactDestinationError(
            f"Analysis destination {study}/analysis/{name} is unavailable; remove or rename "
            f"the occupying entry under the configured results directory, then run `{command}`"
        )

    for parent in (directory, directory / "charts"):
        try:
            mode = parent.stat().st_mode
        except FileNotFoundError:
            continue
        except OSError:
            refuse("." if parent == directory else "charts")
        if not stat.S_ISDIR(mode):
            refuse("." if parent == directory else "charts")
    names = (
        "summary.json",
        "leaderboard.md",
        "hypotheses.md",
        "surprises.md",
        "charts/manifest.json",
    ) + tuple(
        f"charts/{chart}{suffix}" for chart in CHART_IDS for suffix in (".png", ".svg", "_1080.png")
    )
    for name in names:
        try:
            mode = (directory / name).lstat().st_mode
        except FileNotFoundError:
            continue
        except OSError:
            refuse(name)
        if not (stat.S_ISREG(mode) or stat.S_ISLNK(mode)):
            refuse(name)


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
