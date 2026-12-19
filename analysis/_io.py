"""Atomic analysis artifact writes."""

from __future__ import annotations

import json
import os
import tempfile
from contextlib import suppress
from pathlib import Path

from crucible.security import analysis_recovery_command, first_occupying_entry, occupancy_recovery

from .load import AnalysisError


class ArtifactDestinationError(AnalysisError):
    """Static occupied analysis destination refusal (not atomic multiwrite safety)."""


def preflight_artifact_destinations(
    directory: Path, study: str, run_id: str | None, *, results_dir: Path | None = None
) -> None:
    from .charts import CHART_IDS

    command = analysis_recovery_command(study, run_id)
    root = results_dir if results_dir is not None else directory.parent.parent

    def refuse(name: str) -> None:
        raise ArtifactDestinationError(occupancy_recovery(name, command))

    for name in (f"{study}/analysis", f"{study}/analysis/charts"):
        try:
            occupying = first_occupying_entry(root, name, directory=True)
        except OSError:
            raise ArtifactDestinationError(
                f"Analysis destinations cannot be inspected; re-run `{command}`"
            ) from None
        if occupying is not None:
            refuse(occupying)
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
            occupying = first_occupying_entry(root, f"{study}/analysis/{name}")
        except OSError:
            raise ArtifactDestinationError(
                f"Analysis destinations cannot be inspected; re-run `{command}`"
            ) from None
        if occupying is not None:
            refuse(occupying)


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
