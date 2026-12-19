"""Security helpers: private-seed HMAC hashing, path containment, endpoint checks."""

from __future__ import annotations

import errno
import hashlib
import hmac
import ipaddress
import os
import re
import shlex
import stat
from pathlib import Path
from urllib.parse import urlparse

# Known private seed identity keys that must never leave the engine in ``Result.meta``: the
# full HMAC ``seed_key`` and a raw ``private_seed``. The runner writes neither into results
# (private identity lives in the run's seed index), but supplied or older records might, so
# every public dump (results API, analysis records) drops exactly these keys. This is a
# named-field redaction, not a scrub of arbitrary secrets in other metadata.
PRIVATE_SEED_META_KEYS: tuple[str, ...] = ("seed_key", "private_seed")


def strip_private_seed_meta(meta: object) -> None:
    """Remove the known private seed identity keys from a dumped ``meta`` dict in place."""
    if isinstance(meta, dict):
        for key in PRIVATE_SEED_META_KEYS:
            meta.pop(key, None)


class PathContainmentError(PermissionError):
    """Raised when a relative path escapes its configured root directory."""


def analysis_recovery_command(study: str, run_id: str | None = None) -> str:
    """Build recovery from the caller's validated request, never persisted metadata."""

    def quote(value: str) -> str:
        return value if re.fullmatch(r"[A-Za-z0-9._-]+", value) else shlex.quote(value)

    scope = f" --run-id {quote(run_id)}" if run_id is not None else ""
    return f"crucible analyze --study {quote(study)}{scope} --force"


class NonRegularInputError(ValueError):
    """The captured descriptor, not a later pathname, was nonregular."""


def first_occupying_entry(root: Path, ref: str, *, directory: bool = False) -> str | None:
    """Find the first nonlink special leaf/nondirectory prefix using metadata only.

    Allowed ancestor links remain the caller's containment policy. Links themselves
    are not classified as occupying nonlink entries or followed to inspect their type.
    """
    relative = Path(ref)
    if relative.is_absolute() or ".." in relative.parts or "\0" in ref:
        raise PathContainmentError("Invalid relative input path")
    try:
        mode = root.lstat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISLNK(mode) and not stat.S_ISDIR(mode):
        return "."
    current = root
    parts = relative.parts
    for index, part in enumerate(parts):
        current = current / part
        try:
            mode = current.lstat().st_mode
        except FileNotFoundError:
            return None
        if stat.S_ISLNK(mode):
            continue
        wants_directory = index < len(parts) - 1 or directory
        if not (stat.S_ISDIR(mode) if wants_directory else stat.S_ISREG(mode)):
            return Path(*parts[: index + 1]).as_posix()
    return None


def occupancy_from_error(root: Path, ref: str, error: Exception) -> str | None:
    """Retain descriptor identity; inspect prefixes only for pre-fstat OS failures."""
    if isinstance(error, NonRegularInputError):
        return Path(ref).as_posix()
    if isinstance(error, OSError) and error.errno in (errno.ENXIO, errno.ENODEV, errno.ENOTDIR):
        try:
            return first_occupying_entry(root, ref)
        except OSError:
            return None  # Preserve the original typed error; do not invent occupancy.
    return None


def occupancy_recovery(entry: str, command: str, *, namespace: str = "results") -> str:
    selected = (
        f"the configured {namespace} directory"
        if entry == "."
        else f"`{entry}` under the configured {namespace} directory"
    )
    return f"Remove or rename {selected}, then run `{command}`"


def input_error_status(error: Exception) -> int:
    """Public expected input failures without exposing OS diagnostics."""
    if isinstance(error, (FileNotFoundError, NotADirectoryError)):
        return 404
    if isinstance(error, PermissionError):
        return 403
    if isinstance(error, OSError) and error.errno == errno.ENAMETOOLONG:
        return 422
    return 409


def regular_input_path(root: Path, ref: str) -> Path:
    """Keep the selected leaf; refuse links below a trusted root before capture.

    Root ancestors may be links. This is not a mutable-parent race sandbox.
    """
    rel = Path(ref)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts or "\0" in ref:
        raise PathContainmentError("Invalid relative input path")
    current = root.resolve()
    for part in rel.parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise PathContainmentError("Input path is a symlink")
    return current


def read_regular_bytes(path: Path, *, max_bytes: int | None = None) -> bytes:
    """Capture one regular-file descriptor without following a final link or blocking."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise NonRegularInputError("input is not a regular file")
        if max_bytes is not None and info.st_size > max_bytes:
            raise ValueError("input exceeds the size limit")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read() if max_bytes is None else stream.read(max_bytes + 1)
        if max_bytes is not None and len(data) > max_bytes:
            raise ValueError("input exceeds the size limit")
        return data
    finally:
        os.close(fd)


def hash_private_seed(
    study: str,
    seed: int | str,
    key: str | None = None,
) -> tuple[str, str]:
    """Compute keyed HMAC-SHA256 for a private seed.

    Returns ``(seed_key, masked_display)`` where ``seed_key`` is the full hex digest
    used internally for resume/deduplication and ``masked_display`` is
    ``#<first4>…<last2>`` for public JSONL, SSE, and UI outputs.
    """
    hmac_key = key if key is not None else os.environ.get("CRUCIBLE_SEED_HMAC_KEY", "")
    if not hmac_key:
        raise ValueError(
            "CRUCIBLE_SEED_HMAC_KEY must be set in the environment for private-seed runs"
        )
    msg = f"{study}:{seed}".encode()
    digest = hmac.new(hmac_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    masked = f"#{digest[:4]}\u2026{digest[-2:]}"
    return digest, masked


def resolve_contained_path(base_dir: Path, ref: str) -> Path:
    """Resolve ``ref`` strictly within ``base_dir``, rejecting traversal and symlinks."""
    if not ref or ref.strip() == "":
        raise PathContainmentError("Empty path reference")
    rel = Path(ref)
    if rel.is_absolute() or ".." in rel.parts:
        raise PathContainmentError("Path traversal or absolute path is not allowed")

    root = base_dir.resolve()
    candidate = (root / rel).resolve()
    if not candidate.is_relative_to(root):
        raise PathContainmentError("Resolved path escapes root directory")
    return candidate


def is_private_endpoint(endpoint: str) -> bool:
    """Return True if endpoint host is localhost, loopback, or RFC1918 private IP."""
    parsed = urlparse(endpoint)
    host = parsed.hostname
    if not host:
        return False
    lowered = host.lower()
    if lowered in {"localhost", "127.0.0.1", "::1"} or lowered.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private
    except ValueError:
        return False
