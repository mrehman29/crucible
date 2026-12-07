from pathlib import Path

collect_ignore_glob = ["*"]


def pytest_ignore_collect(collection_path: Path, config) -> bool:
    return "repo" in collection_path.parts or "hidden_tests" in collection_path.parts
