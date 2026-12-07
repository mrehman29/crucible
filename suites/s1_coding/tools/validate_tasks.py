"""Validate original/reference behavior for every generated S1 task."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from suites.s1_coding.patch import apply

ROOT = Path(__file__).parents[1]


def _run_hidden(work: Path, timeout: int) -> subprocess.CompletedProcess[bytes] | None:
    env = {**os.environ, "PYTHONPATH": str(work)}
    try:
        return subprocess.run(
            ["python3", "-m", "unittest", "discover", "-s", "hidden_tests"],
            cwd=work,
            env=env,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return None


def validate(repeat: int = 1) -> tuple[int, int]:
    passed = failed = 0
    for task in sorted((ROOT / "tasks").glob("s1-*")):
        with tempfile.TemporaryDirectory(prefix="s1-validate-") as directory:
            work = Path(directory)
            shutil.copytree(task / "repo", work, dirs_exist_ok=True)
            shutil.copytree(task / "hidden_tests", work / "hidden_tests")
            meta = (task / "meta.yaml").read_text()
            timeout = int(
                next(
                    line.split(":", 1)[1]
                    for line in meta.splitlines()
                    if line.startswith("hidden_timeout_s:")
                )
            )
            original = _run_hidden(work, timeout)
            try:
                apply(work, (task / "solution.patch").read_text())
            except (OSError, ValueError):
                original = None
                fixed = None
            else:
                fixed = _run_hidden(work, timeout)
            stable = True
            for _ in range(max(0, repeat - 1)):
                with tempfile.TemporaryDirectory(prefix="s1-repeat-") as repeat_dir:
                    repeat_work = Path(repeat_dir)
                    shutil.copytree(task / "repo", repeat_work, dirs_exist_ok=True)
                    shutil.copytree(task / "hidden_tests", repeat_work / "hidden_tests")
                    try:
                        apply(repeat_work, (task / "solution.patch").read_text())
                    except (OSError, ValueError):
                        stable = False
                        break
                    repeat_result = _run_hidden(repeat_work, timeout)
                    if (repeat_result is None) != (fixed is None) or (
                        repeat_result and fixed and repeat_result.returncode != fixed.returncode
                    ):
                        stable = False
                        break
            if (
                original is not None
                and original.returncode != 0
                and fixed is not None
                and fixed.returncode == 0
                and stable
            ):
                passed += 1
            else:
                failed += 1
    return passed, failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()
    good, bad = validate(args.repeat)
    print(f"validated={good} failed={bad}")
    raise SystemExit(1 if bad else 0)
