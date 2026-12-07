"""Confined S1 workspace and tool implementations."""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from crucible.schema import Task
from crucible.security import resolve_contained_path
from suites.s1_coding.patch import apply
from suites.s1_coding.sandbox import BwrapSandbox, DockerSandbox, TrustedLocal


class Workspace:
    def __init__(self, task: Task) -> None:
        source = Path(__file__).parent / str(task.meta.get("task_dir_rel", "")) / "repo"
        self.root = Path(tempfile.mkdtemp(prefix="crucible-s1-"))
        if source.is_dir():
            shutil.copytree(source, self.root, dirs_exist_ok=True)
        self.task = task
        self.started = time.monotonic()
        self.finished = False
        self.counts: dict[str, int] = {}
        kind = str(task.meta.get("sandbox", "auto"))
        if kind == "trusted_local":
            self.sandbox: TrustedLocal = TrustedLocal()
        elif kind == "docker":
            self.sandbox = DockerSandbox(str(task.meta.get("docker_image", "")) or None)
        else:
            self.sandbox = BwrapSandbox() if BwrapSandbox.available() else DockerSandbox()

    @classmethod
    def from_task(cls, task: Task) -> Workspace:
        return cls(task)

    def cleanup(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def __enter__(self) -> Workspace:
        return self

    def __exit__(self, *_: object) -> None:
        self.cleanup()

    @staticmethod
    def tool_schemas() -> list[dict[str, Any]]:
        specs = [
            ("list_files", {"path": {"type": "string", "default": "."}}, []),
            ("read_file", {"path": {"type": "string"}}, ["path"]),
            (
                "write_file",
                {"path": {"type": "string"}, "content": {"type": "string"}},
                ["path", "content"],
            ),
            ("apply_patch", {"unified_diff": {"type": "string"}}, ["unified_diff"]),
            ("run_tests", {}, []),
            ("finish", {}, []),
        ]
        return [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": name,
                    "parameters": {
                        "type": "object",
                        "properties": props,
                        "required": required,
                        "additionalProperties": False,
                    },
                },
            }
            for name, props, required in specs
        ]

    def _path(self, value: str) -> Path:
        path = resolve_contained_path(self.root, value)
        if ".git" in path.relative_to(self.root).parts:
            raise ValueError(".git is not part of the workspace")
        return path

    def execute(self, name: str, args: dict[str, Any]) -> str:
        self.counts[name] = self.counts.get(name, 0) + 1
        if name == "finish":
            self.finished = True
            return "OK: finished. Reply with a one-line summary and no tool calls."
        if (
            time.monotonic() - self.started > float(self.task.meta.get("wall_clock_s", 600))
            or self.finished
        ):
            return "ERROR: budget exhausted; reply with a summary and no tool calls"
        try:
            if name == "list_files":
                base = self._path(str(args.get("path", ".")))
                values = sorted(
                    str(p.relative_to(self.root))
                    for p in base.rglob("*")
                    if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
                )[:500]
                return "OK: " + json.dumps(values)
            if name == "read_file":
                text = self._path(str(args["path"])).read_text()
                limit = int(self.task.meta.get("read_max_chars", 20000))
                return "OK: " + text[:limit]
            if name == "write_file":
                target = self._path(str(args["path"]))
                content = str(args["content"])
                if len(content.encode()) > 200_000:
                    return "ERROR: file too large"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content)
                return "OK: wrote file"
            if name == "apply_patch":
                return "OK: patched " + ", ".join(apply(self.root, str(args["unified_diff"])))
            if name == "run_tests":
                tests = self.root / "tests"
                if not tests.exists():
                    return "OK: no visible tests in this repository"
                result = self.sandbox.run(
                    ["python3", "-I", "-m", "unittest", "discover", "-s", "tests"],
                    work_dir=self.root,
                    timeout_s=float(self.task.meta.get("test_timeout_s", 60)),
                )
                if result.infra_error:
                    return "ERROR: test runner unavailable"
                return ("OK: " if result.exit_code == 0 else "ERROR: ") + (
                    result.stdout + result.stderr
                )[-4000:]
            return f"ERROR: unknown tool {name}"
        except Exception as exc:
            return f"ERROR: {type(exc).__name__}: {exc}"
