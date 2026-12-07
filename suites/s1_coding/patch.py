"""Strict, all-or-nothing unified diff application."""

from __future__ import annotations

from pathlib import Path


def apply(root: Path, diff: str) -> list[str]:
    if not diff.strip():
        raise ValueError("empty patch")
    files: dict[Path, str] = {}
    current: Path | None = None
    old_lines: list[str] = []
    new_lines: list[str] = []
    for line in diff.splitlines(keepends=True):
        if line.startswith("--- "):
            continue
        if line.startswith("+++ "):
            if current is not None:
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
            continue
        if current is None:
            continue
        if line.startswith("@@"):
            continue
        if line.startswith(" "):
            old_lines.pop(0) if old_lines else (_ for _ in ()).throw(ValueError("context mismatch"))
            new_lines.append(line[1:])
        elif line.startswith("-"):
            expected = line[1:]
            if not old_lines or old_lines.pop(0) != expected:
                raise ValueError("context mismatch")
        elif line.startswith("+"):
            new_lines.append(line[1:])
    if current is not None:
        files[current] = "".join(new_lines + old_lines)
    if not files:
        raise ValueError("malformed patch")
    for path, content in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    return [str(p) for p in files]
