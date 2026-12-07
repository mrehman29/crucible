"""Validate original/reference behavior for every generated S1 task."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).parents[1]


def validate() -> tuple[int, int]:
    passed = failed = 0
    for task in sorted((ROOT / "tasks").glob("s1-*")):
        with tempfile.TemporaryDirectory(prefix="s1-validate-") as directory:
            work = Path(directory)
            shutil.copytree(task / "repo", work, dirs_exist_ok=True)
            shutil.copytree(task / "hidden_tests", work / "hidden_tests")
            env = {**os.environ, "PYTHONPATH": str(work)}
            original = subprocess.run(
                ["python3", "-m", "unittest", "discover", "-s", "hidden_tests"],
                cwd=work,
                env=env,
                capture_output=True,
            )
            reference = work / "app.py"
            reference.write_text(
                reference.read_text()
                .replace("sum(values) - 1", "sum(values)")
                .replace("sum(values) - OFFSET", "sum(values)")
            )
            rules = work / "rules.py"
            if rules.exists():
                rules.write_text(rules.read_text().replace("OFFSET = 1", "OFFSET = 0"))
            fixed = subprocess.run(
                ["python3", "-m", "unittest", "discover", "-s", "hidden_tests"],
                cwd=work,
                env=env,
                capture_output=True,
            )
            if original.returncode != 0 and fixed.returncode == 0:
                passed += 1
            else:
                failed += 1
    return passed, failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=1)
    parser.parse_args()
    good, bad = validate()
    print(f"validated={good} failed={bad}")
    raise SystemExit(1 if bad else 0)
