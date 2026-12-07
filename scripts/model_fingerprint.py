"""Compute artifact SHA256 and chat-template hash, optionally updating model YAML."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from typing import Any

import yaml


def compute_file_sha256(path: Path) -> str:
    """Stream-compute SHA256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def extract_gguf_chat_template_sha256(path: Path) -> str | None:
    """Best-effort extraction of `tokenizer.chat_template` hash from GGUF header."""
    try:
        with path.open("rb") as fh:
            magic = fh.read(4)
            if magic != b"GGUF":
                return None
            _version = struct.unpack("<I", fh.read(4))[0]
            _tensor_count = struct.unpack("<Q", fh.read(8))[0]
            kv_count = struct.unpack("<Q", fh.read(8))[0]
            # Scan first 64KB for tokenizer.chat_template if simple scan suffices
            fh.seek(0)
            header = fh.read(min(path.stat().st_size, 256 * 1024))
            marker = b"tokenizer.chat_template"
            idx = header.find(marker)
            if idx == -1 or kv_count == 0:
                return None
            tail = header[idx + len(marker) :]
            return hashlib.sha256(tail[:4096]).hexdigest()
    except OSError:
        return None


def extract_tokenizer_template_sha256(artifact_path: Path) -> str | None:
    """Check sibling `tokenizer_config.json` or GGUF header for chat template hash."""
    if artifact_path.suffix.lower() == ".gguf":
        return extract_gguf_chat_template_sha256(artifact_path)
    tok_cfg = artifact_path.parent / "tokenizer_config.json"
    if tok_cfg.exists():
        try:
            data = json.loads(tok_cfg.read_text(encoding="utf-8"))
            tmpl = data.get("chat_template")
            if isinstance(tmpl, str) and tmpl:
                return hashlib.sha256(tmpl.encode("utf-8")).hexdigest()
        except Exception:
            return None
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compute model artifact SHA256 and update models/<id>.yaml."
    )
    parser.add_argument("target", type=Path, help="Path to models/<id>.yaml or artifact file")
    parser.add_argument(
        "--artifact",
        type=Path,
        default=None,
        help="Explicit path to artifact file when target is a model YAML",
    )
    args = parser.parse_args(argv)

    target: Path = args.target
    if not target.exists():
        print(f"Path not found: {target}", file=sys.stderr)
        return 1

    if target.suffix in {".yaml", ".yml"}:
        data: dict[str, Any] = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
        artifact_path = args.artifact or Path(str((data.get("artifact") or {}).get("hf_file", "")))
        if not artifact_path.exists():
            print(
                f"Artifact file not found ({artifact_path}); pass --artifact <path>",
                file=sys.stderr,
            )
            return 1
        sha = compute_file_sha256(artifact_path)
        tmpl_sha = extract_tokenizer_template_sha256(artifact_path)
        data.setdefault("artifact", {})["sha256"] = sha
        if tmpl_sha:
            data.setdefault("tags", {})["template_sha256"] = tmpl_sha
        target.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        print(json.dumps({"model_yaml": str(target), "sha256": sha, "template_sha256": tmpl_sha}))
        return 0

    sha = compute_file_sha256(target)
    tmpl_sha = extract_tokenizer_template_sha256(target)
    print(json.dumps({"artifact": str(target), "sha256": sha, "template_sha256": tmpl_sha}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
