"""Strict, all-or-nothing unified diff application."""

from __future__ import annotations

import re
from pathlib import Path


def apply(root: Path, diff: str) -> list[str]:
    if not diff.strip():
        raise ValueError("empty patch")
    files: dict[Path, str] = {}
    current: Path | None = None
    old_lines: list[str] = []
    new_lines: list[str] = []
    cursor = 0
    hunk_start = 0
    hunk_lines: list[str] = []

    def finish_hunk() -> None:
        nonlocal cursor, new_lines, hunk_lines
        if not hunk_lines:
            return
        if hunk_start > len(old_lines):
            raise ValueError("hunk starts past end of file")
        new_lines.extend(old_lines[cursor:hunk_start])
        cursor = hunk_start
        for hunk_line in hunk_lines:
            if hunk_line.startswith((" ", "-")):
                if cursor >= len(old_lines) or old_lines[cursor] != hunk_line[1:]:
                    raise ValueError("context mismatch")
                if hunk_line.startswith(" "):
                    new_lines.append(old_lines[cursor])
                cursor += 1
            elif hunk_line.startswith("+"):
                new_lines.append(hunk_line[1:])
        hunk_lines = []

    for line in diff.splitlines(keepends=True):
        if line.startswith("--- "):
            continue
        if line.startswith("+++ "):
            if current is not None:
                finish_hunk()
                new_lines.extend(old_lines[cursor:])
                files[current] = "".join(new_lines)
            name = line[4:].strip().split("\t", 1)[0]
            if name == "/dev/null":
                current = None
            else:
                current = Path(name[2:] if name.startswith(("a/", "b/")) else name)
                if current.is_absolute() or ".." in current.parts or ".git" in current.parts:
                    raise ValueError("path escapes workspace")
                target = root / current
                old_lines = target.read_text().splitlines(keepends=True) if target.exists() else []
                new_lines = []
                cursor = 0
                hunk_start = 0
            continue
        if current is None:
            continue
        if line.startswith("@@"):
            finish_hunk()
            match = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
            hunk_start = int(match.group(1)) - 1 if match else cursor
            continue
        if line.startswith((" ", "-", "+")):
            hunk_lines.append(line)
    if current is not None:
        finish_hunk()
        new_lines.extend(old_lines[cursor:])
        files[current] = "".join(new_lines)
    if not files:
        raise ValueError("malformed patch")
    for path, content in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    return [str(p) for p in files]
