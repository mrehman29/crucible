"""Security helpers: private-seed HMAC hashing, path containment, endpoint checks."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
from pathlib import Path
from urllib.parse import urlparse


class PathContainmentError(PermissionError):
    """Raised when a relative path escapes its configured root directory."""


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
