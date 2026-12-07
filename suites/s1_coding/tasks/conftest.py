from pathlib import Path


def pytest_ignore_collect(collection_path: Path, config) -> bool:
    return "repo" in collection_path.parts or "hidden_tests" in collection_path.parts
