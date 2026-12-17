"""Write one immutable, self-describing snapshot of a public-run analysis for submission.

The snapshot is built from a single read of ``results/<study>/analysis/summary.json`` taken
under the study's shared analysis lock, so its provenance (run id, seed sets, inputs
fingerprint) and its leaderboard rows always come from the same persisted payload; the
separately written ``leaderboard.md`` is never read. Only a public-only, single-run analysis
is accepted, and only aggregate rows are copied: no records, prompts, answers or seeds.

Usage (from the repository root, after ``crucible analyze --run-id <run_id>``)::

    uv run python scripts/public_snapshot.py --study <study> --run-id <run_id>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

from crucible.runner import validate_run_id
from crucible.security import PathContainmentError, resolve_contained_path
from crucible.service import ServiceContext, ServiceError
from crucible.service.analysis import analysis_lock

_STUDY_NAME = re.compile(r"^[a-z0-9_-]+$")
_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")


def _cell(value: Any) -> str:
    """Display form of one table cell: pipes escaped, line breaks flattened.

    Only the readable tables use this; the fenced JSON block keeps the exact values.
    """
    text = value if isinstance(value, str) else json.dumps(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", " ")
    return text.replace("\\", "\\\\").replace("|", "\\|")


_ROW_KEYS = (
    "label",
    "model_id",
    "score",
    "ci",
    "graded_results",
    "pass_rate",
    "errors",
    "gen_tok_per_s",
)


class SnapshotError(Exception):
    """The persisted analysis cannot be published as a public-run snapshot."""


def _read_summary_once(ctx: ServiceContext, study: str) -> bytes:
    try:
        path = resolve_contained_path(ctx.resolved_results_dir(), f"{study}/analysis/summary.json")
    except PathContainmentError as exc:
        raise SnapshotError("invalid study path") from exc
    try:
        # Shared lock: an `analyze` (exclusive lock) cannot rewrite the summary mid-read.
        with analysis_lock(ctx, study, exclusive=False):
            if not path.is_file():
                raise SnapshotError(f"no persisted analysis for {study!r}; run analyze first")
            return path.read_bytes()
    except ServiceError as exc:
        raise SnapshotError(str(exc)) from exc


def build_snapshot(raw: bytes, *, study: str, run_id: str) -> tuple[dict[str, Any], str]:
    """Verify the summary payload and return (snapshot dict, Markdown document)."""
    try:
        summary = json.loads(raw)
    except ValueError as exc:
        raise SnapshotError("analysis summary is not valid JSON") from exc
    if not isinstance(summary, dict) or summary.get("stub"):
        raise SnapshotError("analysis summary is incomplete")
    if summary.get("study") != study:
        raise SnapshotError(f"analysis summary belongs to {summary.get('study')!r}, not {study!r}")
    if summary.get("run_id") != run_id:
        raise SnapshotError(
            f"persisted analysis is for run {summary.get('run_id')!r}, not {run_id!r}; "
            f"run `crucible analyze --study studies/{study} --run-id {run_id}` first"
        )
    seed_sets = summary.get("seed_sets")
    if seed_sets != ["public"]:
        raise SnapshotError(
            f"analysis covers seed sets {seed_sets!r}; only a public-only run can be submitted"
        )
    fingerprint = summary.get("inputs_fingerprint")
    if not isinstance(fingerprint, str) or not _FINGERPRINT.match(fingerprint):
        raise SnapshotError("analysis summary has no inputs_fingerprint")
    leaderboard = summary.get("leaderboard")
    if not isinstance(leaderboard, list) or not leaderboard:
        raise SnapshotError("analysis summary has no leaderboard rows")
    raw_models = summary.get("models")
    models: dict[str, Any] = raw_models if isinstance(raw_models, dict) else {}
    rows = []
    for row in leaderboard:
        if not isinstance(row, dict):
            raise SnapshotError("malformed leaderboard row")
        label = str(row.get("label"))
        raw_model = models.get(label)
        model: dict[str, Any] = raw_model if isinstance(raw_model, dict) else {}
        raw_efficiency = row.get("efficiency")
        efficiency: dict[str, Any] = raw_efficiency if isinstance(raw_efficiency, dict) else {}
        rows.append(
            {
                "label": label,
                "model_id": model.get("model_id"),
                "score": row.get("score"),
                "ci": row.get("ci"),
                "graded_results": row.get("n"),
                "pass_rate": row.get("pass_rate"),
                "errors": row.get("error_total"),
                "gen_tok_per_s": efficiency.get("gen_tok_per_s"),
            }
        )
    provenance: dict[str, Any] = {
        "study": study,
        "run_id": run_id,
        "seed_sets": seed_sets,
        "inputs_fingerprint": fingerprint,
        "engine_version": summary.get("engine_version"),
        "total_results": summary.get("total_results"),
        "summary_sha256": hashlib.sha256(raw).hexdigest(),
    }
    snapshot: dict[str, Any] = {"provenance": provenance, "leaderboard": rows}
    lines = [
        f"# Crucible public-run snapshot: {study} / {run_id}",
        "",
        "Generated by `scripts/public_snapshot.py` from one locked read of",
        "`results/<study>/analysis/summary.json`. Provenance and rows below come from that",
        "same payload. `Graded results` counts scored result records, not distinct tasks.",
        "",
        "| Provenance | Value |",
        "|---|---|",
    ]
    for key, value in provenance.items():
        lines.append(f"| {key} | {_cell(json.dumps(value))} |")
    lines += [
        "",
        "| Label | Model ID | Score | 95% CI | Graded results | Pass rate | Errors | Gen tok/s |",
        "|---|---|---:|---|---:|---:|---:|---:|",
    ]
    for item in rows:
        lines.append("| " + " | ".join(_cell(item[key]) for key in _ROW_KEYS) + " |")
    payload = json.dumps(snapshot, indent=2, sort_keys=True)
    # A fence longer than any backtick run in the payload cannot be closed by a value.
    fence = "`" * max(3, max((len(run) for run in re.findall(r"`+", payload)), default=0) + 1)
    lines += ["", f"{fence}json", payload, fence, ""]
    return snapshot, "\n".join(lines)


def _accept_identical_existing(target: Path, data: bytes) -> None:
    """Accept an existing snapshot only if it is a regular file (not a symlink) with
    exactly ``data``; make it read-only through the same open descriptor."""
    try:
        # O_NONBLOCK: opening a FIFO read-only would otherwise wait for a writer before the
        # fstat check below could refuse it (no effect on regular-file reads).
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(target, flags)
    except OSError as exc:  # ELOOP: a symlink at the final component
        raise SnapshotError(f"{target} exists but is not a regular file; refusing it") from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise SnapshotError(f"{target} exists but is not a regular file; refusing it")
        with os.fdopen(os.dup(fd), "rb") as handle:
            existing = handle.read()
        if existing != data:
            raise SnapshotError(
                f"{target} already exists with different content; snapshots are immutable"
            )
        if info.st_mode & 0o222:
            os.fchmod(fd, stat.S_IMODE(info.st_mode) & ~0o222)
    finally:
        os.close(fd)


def write_immutable(directory: Path, name: str, content: str) -> Path:
    """Create ``directory/name`` exactly once; an identical existing file is accepted."""
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / name
    data = content.encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(dir=directory, prefix=f".{name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o444)
        try:
            os.link(tmp, target)  # atomic, and fails instead of replacing an existing file
        except FileExistsError:
            _accept_identical_existing(target, data)
    finally:
        tmp.unlink(missing_ok=True)
    return target


def create_snapshot(root: Path, study: str, run_id: str) -> Path:
    study = Path(study).name
    if not _STUDY_NAME.match(study):
        raise SnapshotError(f"invalid study name {study!r}")
    try:
        run_id = validate_run_id(run_id)
    except ValueError as exc:
        raise SnapshotError(str(exc)) from exc
    ctx = ServiceContext(root_dir=root)
    raw = _read_summary_once(ctx, study)
    snapshot, document = build_snapshot(raw, study=study, run_id=run_id)
    fingerprint = snapshot["provenance"]["inputs_fingerprint"]
    summary_sha = snapshot["provenance"]["summary_sha256"]
    try:
        out_dir = resolve_contained_path(ctx.resolved_results_dir(), f"{study}/submissions")
    except PathContainmentError as exc:
        raise SnapshotError("invalid submissions path") from exc
    # Two identities: the portable inputs fingerprint (what was analysed) and the exact
    # summary payload's SHA-256 (what is published). A relocated, re-analysed checkout keeps
    # the fingerprint but may persist a different payload; it gets its own snapshot name
    # instead of colliding with the immutable earlier one.
    name = f"public-{run_id}-{fingerprint[:16]}-{summary_sha[:16]}.md"
    return write_immutable(out_dir, name, document)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--study", required=True, help="study name or studies/<name> path")
    parser.add_argument("--run-id", required=True, help="the validated public run id")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    args = parser.parse_args(argv)
    try:
        path = create_snapshot(args.root, args.study, args.run_id)
    except SnapshotError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
