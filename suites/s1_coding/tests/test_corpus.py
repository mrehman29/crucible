from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parents[1] / "tasks"


def test_corpus_has_expected_layout_and_categories() -> None:
    tasks = sorted(ROOT.glob("s1-*/meta.yaml"))
    assert len(tasks) == 42
    categories = Counter(path.parent.name.split("-", 2)[1] for path in tasks)
    assert set(categories) == {
        "logic",
        "api_misuse",
        "concurrency",
        "feature",
        "refactor",
        "perf",
        "cross_file",
    }
    assert all(count == 6 for count in categories.values())
    for meta in tasks:
        task = meta.parent
        assert all(
            (task / name).exists()
            for name in ("repo", "issue.md", "hidden_tests", "solution.patch")
        )
