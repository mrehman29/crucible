"""Tests for security, private-seed HMAC, path containment, and model-name integrity."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from crucible.security import (
    PathContainmentError,
    hash_private_seed,
    is_private_endpoint,
    resolve_contained_path,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_NAME_RE = re.compile(
    r"(?:qwen|gemma|mistral|quantduel|\bllama(?!(?:cpp|_cpp|\.cpp|-server)))",
    re.IGNORECASE,
)


def test_hash_private_seed_format_and_requires_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CRUCIBLE_SEED_HMAC_KEY", raising=False)
    with pytest.raises(ValueError, match="CRUCIBLE_SEED_HMAC_KEY"):
        hash_private_seed("study1", 42)

    digest1, masked1 = hash_private_seed("study1", 42, key="secret-key")
    digest2, masked2 = hash_private_seed("study1", 42, key="secret-key")
    assert digest1 == digest2
    assert len(digest1) == 64
    assert masked1 == masked2
    assert masked1.startswith("#")
    assert "\u2026" in masked1
    assert len(masked1) == 8  # '#' + 4 + '…' + 2


def test_resolve_contained_path_rejects_traversal_and_symlinks(tmp_path: Path) -> None:
    root = tmp_path / "outputs"
    root.mkdir()
    inside = root / "run1" / "task.json"
    inside.parent.mkdir()
    inside.write_text("{}")

    outside = tmp_path / "secret.txt"
    outside.write_text("top-secret")
    symlink = root / "escape.json"
    symlink.symlink_to(outside)

    assert resolve_contained_path(root, "run1/task.json") == inside.resolve()

    for bad in ("", "/etc/passwd", "../secret.txt", "run1/../../secret.txt", "escape.json"):
        with pytest.raises(PathContainmentError):
            resolve_contained_path(root, bad)


def test_is_private_endpoint() -> None:
    assert is_private_endpoint("http://127.0.0.1:8091/v1") is True
    assert is_private_endpoint("http://localhost:1234/v1") is True
    assert is_private_endpoint("http://192.168.1.50:1234/v1") is True
    assert is_private_endpoint("http://10.0.0.12:8000/v1") is True
    assert is_private_endpoint("https://api.example.com/v1") is False


def test_model_name_regex_matches_prohibited_and_allows_llamacpp() -> None:
    assert FORBIDDEN_NAME_RE.search("use qwen4 here") is not None
    assert FORBIDDEN_NAME_RE.search("llama-3-8b") is not None
    assert FORBIDDEN_NAME_RE.search("quantduel") is not None
    assert FORBIDDEN_NAME_RE.search("backend = 'llamacpp'") is None
    assert FORBIDDEN_NAME_RE.search("llama-server --ctx-size") is None
    assert FORBIDDEN_NAME_RE.search("engine: llama.cpp") is None


def test_no_model_names_or_study_labels_in_crucible_code() -> None:
    violations: list[str] = []
    for scan_dir in (REPO_ROOT / "crucible", REPO_ROOT / "suites"):
        if not scan_dir.exists():
            continue
        for file_path in scan_dir.rglob("*"):
            if not file_path.is_file():
                continue
            if file_path.suffix in {".pyc", ".png", ".svg"} or file_path.name == "README.md":
                continue
            text = file_path.read_text(encoding="utf-8", errors="ignore")
            for lineno, line in enumerate(text.splitlines(), start=1):
                if FORBIDDEN_NAME_RE.search(line):
                    rel = file_path.relative_to(REPO_ROOT)
                    violations.append(f"{rel}:{lineno}: {line.strip()}")
    assert not violations, "Forbidden model/study names found:\n" + "\n".join(violations)


def _git(root: Path, *args: str, env: dict[str, str] | None = None) -> bytes:
    import subprocess

    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, env=env).stdout


def _indexed_live_report_paths(root: Path, env: dict[str, str] | None = None) -> list[str]:
    """Paths the Git index holds under report/ outside report/templates/ (NUL-separated,
    so names with spaces or newlines are read whole)."""
    listed = _git(root, "ls-files", "-z", "--", "report", env=env)
    return [
        path.decode("utf-8", errors="surrogateescape")
        for path in listed.split(b"\0")
        if path and not path.startswith(b"report/templates/")
    ]


def _git_root() -> Path:
    import shutil

    if shutil.which("git") is None or not (REPO_ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    return REPO_ROOT


def test_live_report_outputs_are_ignored_and_never_indexed() -> None:
    import subprocess

    root = _git_root()

    def ignored(path: str) -> bool:
        return (
            subprocess.run(["git", "check-ignore", "-q", path], cwd=root, check=False).returncode
            == 0
        )

    for path in (
        "report/study_x/latest/summary.md",
        "report/study_x/run-new/fact_check.md",
        "report/study_x/latest/charts/speed-0123456789abcdef.png",
        "report/quantduel/latest/summary.md",
    ):
        assert ignored(path), path
    assert not ignored("report/templates/new-template.md.j2")
    # Reviewed releases live in docs/publications/, never under the runtime report root:
    # the index holds nothing under report/ but the templates.
    assert _indexed_live_report_paths(root) == []


@pytest.mark.parametrize(
    "path",
    [
        "report/quantduel/latest/summary.md",
        "report/study x/run 1/summary.md",
        "report/study_x/latest/sum\nmary.md",
    ],
)
def test_indexed_live_report_paths_are_detected_in_an_isolated_index(
    tmp_path: Path, path: str
) -> None:
    """Mutation control for the assertion above: a live report path added to a temporary
    copy of the index (the repository's own index is untouched) is reported, whitespace and
    newlines included."""
    import os
    import shutil

    root = _git_root()
    git_dir = Path(_git(root, "rev-parse", "--absolute-git-dir").decode().strip())
    index = tmp_path / "index"
    shutil.copyfile(git_dir / "index", index)
    real_index = (git_dir / "index").read_bytes()
    env = {**os.environ, "GIT_INDEX_FILE": str(index)}
    assert _indexed_live_report_paths(root, env) == []  # control
    empty_blob = "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"
    _git(root, "update-index", "--add", "--cacheinfo", f"100644,{empty_blob},{path}", env=env)
    assert _indexed_live_report_paths(root, env) == [path]
    assert (git_dir / "index").read_bytes() == real_index
