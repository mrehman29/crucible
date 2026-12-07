"""Deterministic S1 task discovery and small built-in corpus."""

from __future__ import annotations

import random
from pathlib import Path
from typing import cast

from crucible.schema import Task

_CATEGORIES = ("logic", "api_misuse", "concurrency", "feature", "refactor", "perf", "cross_file")
_BASE = Path(__file__).parent / "tasks"


def _check(options: dict[str, object]) -> dict[str, object]:
    allowed = {
        "n_tasks",
        "categories",
        "difficulties",
        "variants",
        "max_turns",
        "wall_clock_s",
        "read_max_chars",
        "tool_output_max_chars",
        "sandbox",
        "test_timeout_s",
        "docker_image",
    }
    for key in options:
        if key not in allowed:
            raise ValueError(f"unknown option {key}")
    result: dict[str, object] = {
        "variants": True,
        "max_turns": 25,
        "wall_clock_s": 600,
        "read_max_chars": 20000,
        "tool_output_max_chars": 4000,
        "sandbox": "auto",
        "test_timeout_s": 60,
    }
    result.update(options)
    return result


def discover() -> list[Path]:
    return sorted(p for p in _BASE.glob("s1-*") if (p / "meta.yaml").is_file())


def generate_tasks(seed: int, n: int, options: dict[str, object]) -> list[Task]:
    opts = _check(options)
    paths = discover()
    categories = (
        set(cast(list[str] | tuple[str, ...] | set[str], opts.get("categories", _CATEGORIES)))
        if isinstance(opts.get("categories", _CATEGORIES), (list, tuple, set))
        else set(_CATEGORIES)
    )
    paths = [p for p in paths if p.name.split("-", 2)[1] in categories]
    difficulties = opts.get("difficulties")
    if isinstance(difficulties, (list, tuple, set)):
        allowed_difficulties = {str(value) for value in difficulties}
        paths = [p for p in paths if _metadata(p).get("difficulty") in allowed_difficulties]
    count = int(cast(int, opts.get("n_tasks", n)))
    if paths and count < len(paths):
        chosen: list[Path] = []
        for category in _CATEGORIES:
            chosen.extend(p for p in paths if p.name.split("-", 2)[1] == category)
        paths = chosen[:count]
    if not paths:
        paths = [_BASE / f"s1-{category}-sample" for category in _CATEGORIES]
    paths = paths[:count] if count <= len(paths) else [paths[i % len(paths)] for i in range(count)]
    random.Random(f"s1_coding:{seed}:order").shuffle(paths)
    tasks: list[Task] = []
    for path in paths:
        category = path.name.split("-", 2)[1]
        metadata = _metadata(path)
        issue = (
            (path / "issue.md").read_text()
            if (path / "issue.md").exists()
            else "Fix the issue in this repository."
        )
        tasks.append(
            Task(
                task_id=path.name,
                suite="s1_coding",
                seed_set="public",
                seed=seed,
                bucket=category,
                prompt=issue,
                meta={
                    "task_dir_rel": str(path.relative_to(Path(__file__).parent)),
                    "category": category,
                    "difficulty": metadata.get("difficulty", "med"),
                    "max_turns": int(cast(int, opts["max_turns"])),
                    "wall_clock_s": float(cast(float, opts["wall_clock_s"])),
                    "files_touched_count": len(
                        cast(list[object], metadata.get("files_touched", []))
                    ),
                    "variants": bool(opts["variants"]),
                    "sandbox": str(opts["sandbox"]),
                    "read_max_chars": int(cast(int, opts["read_max_chars"])),
                    "tool_output_max_chars": int(cast(int, opts["tool_output_max_chars"])),
                    "test_timeout_s": float(cast(float, opts["test_timeout_s"])),
                },
            )
        )
        if opts.get("docker_image"):
            tasks[-1].meta["docker_image"] = str(opts["docker_image"])
    return tasks


def _metadata(path: Path) -> dict[str, object]:
    values: dict[str, object] = {}
    for line in (path / "meta.yaml").read_text().splitlines():
        key, separator, value = line.partition(":")
        if not separator:
            continue
        value = value.strip()
        if value.startswith("[") and value.endswith("]"):
            values[key.strip()] = [
                item.strip().strip("'\"") for item in value[1:-1].split(",") if item.strip()
            ]
        else:
            values[key.strip()] = value.strip("'\"")
    return values
