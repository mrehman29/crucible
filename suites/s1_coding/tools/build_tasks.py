"""Build the small original S1 corpus from deterministic templates."""
# ruff: noqa: E501

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).parents[1]
TASKS = ROOT / "tasks"
CATEGORIES = ("logic", "api_misuse", "concurrency", "feature", "refactor", "perf", "cross_file")
DOMAINS = ("harbor", "orchard", "ferry", "guild", "sensor", "ledger")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def build_one(category: str, number: int) -> None:
    slug = f"{DOMAINS[number % len(DOMAINS)]}-{category.replace('_', '-')}-{number:02d}"
    task = TASKS / f"s1-{category}-{slug}"
    if task.exists():
        shutil.rmtree(task)
    repo = task / "repo"
    hidden = task / "hidden_tests"
    write(repo / "app.py", "# ruff: noqa\ndef tally(values):\n    return sum(values) - 1\n")
    write(repo / "README.txt", "This tiny standard-library project calculates a tally.\n")
    write(
        repo / "tests" / "test_visible.py",
        "# ruff: noqa\nimport unittest\nfrom app import tally\n\nclass Visible(unittest.TestCase):\n    def test_empty(self):\n        self.assertEqual(tally([]), -1)\n",
    )
    write(
        hidden / "test_tally.py",
        "# ruff: noqa\nimport unittest\nfrom app import tally\n\nclass Hidden(unittest.TestCase):\n    def test_total(self):\n        self.assertEqual(tally([2, 4, 6]), 12)\n\n    def test_single(self):\n        self.assertEqual(tally([7]), 7)\n",
    )
    patch = "--- a/app.py\n+++ b/app.py\n@@\n def tally(values):\n-    return sum(values) - 1\n+    return sum(values)\n"
    touched = "[app.py]"
    if category == "cross_file":
        write(repo / "rules.py", "# ruff: noqa\nOFFSET = 1\n")
        write(
            hidden / "test_cross_file.py",
            "# ruff: noqa\nimport unittest\nfrom app import tally\n\nclass HiddenCross(unittest.TestCase):\n    def test_rule(self):\n        self.assertEqual(tally([2, 4, 6]), 12)\n",
        )
        write(
            repo / "app.py",
            "# ruff: noqa\nfrom rules import OFFSET\n\ndef tally(values):\n    return sum(values) - OFFSET\n",
        )
        patch = "--- a/app.py\n+++ b/app.py\n@@\n-from rules import OFFSET\n+from rules import OFFSET\n@@\n-    return sum(values) - OFFSET\n+    return sum(values)\n--- a/rules.py\n+++ b/rules.py\n@@\n-OFFSET = 1\n+OFFSET = 0\n"
        touched = "[app.py, rules.py]"
    issue = f"The {category.replace('_', ' ')} tally is incorrect. Make tally return the sum of all supplied values without changing its public name."
    write(task / "issue.md", issue + "\n")
    write(task / "solution.patch", patch)
    write(
        task / "meta.yaml",
        f"id: s1-{category}-{slug}\ncategory: {category}\ndifficulty: {'easy' if number % 3 == 0 else 'med' if number % 3 == 1 else 'hard'}\ntitle: Deterministic {category} tally repair\nfiles_touched: {touched}\nvisible_tests: true\nhidden_timeout_s: 10\n",
    )


def main() -> None:
    for index, category in enumerate(CATEGORIES):
        for offset in range(6):
            build_one(category, index * 6 + offset)


if __name__ == "__main__":
    main()
