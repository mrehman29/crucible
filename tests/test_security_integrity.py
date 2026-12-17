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


def test_live_report_outputs_are_ignored_but_reviewed_release_files_stay_tracked() -> None:
    import shutil
    import subprocess

    root = Path(__file__).resolve().parents[1]
    if shutil.which("git") is None or not (root / ".git").exists():
        pytest.skip("not a git checkout")

    def ignored(path: str) -> bool:
        # Index-aware: a tracked file is never reported as ignored.
        return (
            subprocess.run(["git", "check-ignore", "-q", path], cwd=root, check=False).returncode
            == 0
        )

    tracked = subprocess.run(
        ["git", "ls-files", "report"], cwd=root, check=True, capture_output=True, text=True
    ).stdout.split()
    # New live outputs, even inside a folder that holds tracked release files.
    for path in (
        "report/study_x/latest/summary.md",
        "report/study_x/run-new/fact_check.md",
        "report/study_x/latest/charts/speed-0123456789abcdef.png",
    ):
        assert ignored(path), path
    for path in tracked:
        folder = path.rsplit("/", 1)[0]
        if path.startswith("report/templates/"):
            assert not ignored(path), path
            continue
        assert ignored(f"{folder}/unreviewed-run-output.md"), folder
        assert ignored(f"{folder}/charts/chart-0123456789abcdef.png"), folder
        # Reviewed release files already in Git keep being tracked.
        assert not ignored(path), path
    assert not ignored("report/templates/new-template.md.j2")
