"""Tests for scripts/public_snapshot.py (public-run submission snapshots)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import shutil
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from crucible.service import ServiceContext
from crucible.service.analysis import get_analysis

from .conftest import result, write_jsonl

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "public_snapshot", REPO_ROOT / "scripts" / "public_snapshot.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


snapshot_tool = _load_script()


def _public_run(tmp_path: Path, run_id: str = "pub1") -> dict[str, Any]:
    shutil.copytree(REPO_ROOT / "models", tmp_path / "models")
    shutil.copytree(REPO_ROOT / "studies", tmp_path / "studies")
    records = [
        result(label=label, score=score, suite="_smoke_math", seed=seed).model_copy(
            update={"study": "_ci_smoke", "run_id": run_id}
        )
        for label, score in (("A", 1.0), ("B", 0.5))
        for seed in (1, 2)
    ]
    write_jsonl(tmp_path / f"results/_ci_smoke/raw/{run_id}/results.jsonl", records)
    return get_analysis(ServiceContext(root_dir=tmp_path), "_ci_smoke", run_id=run_id)


def _embedded_json(document: str) -> dict[str, Any]:
    match = re.search(r"```json\n(.*?)\n```", document, flags=re.S)
    assert match is not None
    loaded = json.loads(match.group(1))
    assert isinstance(loaded, dict)
    return loaded


def test_public_snapshot_binds_provenance_and_rows_from_one_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    summary = _public_run(tmp_path)
    summary_path = tmp_path / "results/_ci_smoke/analysis/summary.json"
    raw = summary_path.read_bytes()
    # A separately written leaderboard file must never feed the snapshot.
    (tmp_path / "results/_ci_smoke/analysis/leaderboard.md").write_text(
        "| X | 999 |\n", encoding="utf-8"
    )
    lock_calls: list[bool] = []
    real_lock = snapshot_tool.analysis_lock

    @contextmanager
    def recording_lock(ctx: Any, study: str, *, exclusive: bool) -> Iterator[None]:
        lock_calls.append(exclusive)
        with real_lock(ctx, study, exclusive=exclusive):
            yield

    monkeypatch.setattr(snapshot_tool, "analysis_lock", recording_lock)
    path = snapshot_tool.create_snapshot(tmp_path, "studies/_ci_smoke", "pub1")
    assert lock_calls == [False]
    fingerprint = summary["inputs_fingerprint"]
    digest = hashlib.sha256(raw).hexdigest()
    assert path == (
        tmp_path / f"results/_ci_smoke/submissions/public-pub1-{fingerprint[:16]}-{digest[:16]}.md"
    )
    assert not path.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
    document = path.read_text(encoding="utf-8")
    payload = _embedded_json(document)
    assert payload["provenance"] == {
        "study": "_ci_smoke",
        "run_id": "pub1",
        "seed_sets": ["public"],
        "inputs_fingerprint": fingerprint,
        "engine_version": summary.get("engine_version"),
        "total_results": summary["total_results"],
        "summary_sha256": hashlib.sha256(raw).hexdigest(),
    }
    assert [row["label"] for row in payload["leaderboard"]] == [
        row["label"] for row in summary["leaderboard"]
    ]
    for row, source in zip(payload["leaderboard"], summary["leaderboard"], strict=True):
        assert row["score"] == source["score"]
        assert row["graded_results"] == source["n"]
        assert row["pass_rate"] == source["pass_rate"]
    # The injected leaderboard.md row must not appear as a snapshot table row (digests may
    # legitimately contain any digit run, so only whole rows are compared).
    assert not any(line.startswith("| X |") for line in document.splitlines())
    assert "X" not in {row["label"] for row in payload["leaderboard"]}
    # Re-running with the same payload is idempotent; the file is not rewritten.
    assert snapshot_tool.create_snapshot(tmp_path, "_ci_smoke", "pub1") == path
    assert (
        snapshot_tool.main(["--study", "_ci_smoke", "--run-id", "pub1", "--root", str(tmp_path)])
        == 0
    )


def test_snapshot_is_immutable_once_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    summary = _public_run(tmp_path)
    digest = hashlib.sha256(
        (tmp_path / "results/_ci_smoke/analysis/summary.json").read_bytes()
    ).hexdigest()
    target = (
        tmp_path
        / "results/_ci_smoke/submissions"
        / f"public-pub1-{summary['inputs_fingerprint'][:16]}-{digest[:16]}.md"
    )
    target.parent.mkdir(parents=True)
    target.write_text("tampered\n", encoding="utf-8")
    with pytest.raises(snapshot_tool.SnapshotError, match="immutable"):
        snapshot_tool.create_snapshot(tmp_path, "_ci_smoke", "pub1")
    assert target.read_text(encoding="utf-8") == "tampered\n"
    assert not list(target.parent.glob(".*.tmp"))


def test_snapshot_refuses_a_different_persisted_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _public_run(tmp_path)
    with pytest.raises(snapshot_tool.SnapshotError, match="not 'other'"):
        snapshot_tool.create_snapshot(tmp_path, "_ci_smoke", "other")
    assert (
        snapshot_tool.main(["--study", "_ci_smoke", "--run-id", "other", "--root", str(tmp_path)])
        == 1
    )
    assert not (tmp_path / "results/_ci_smoke/submissions").exists()


def _summary_bytes(**overrides: Any) -> bytes:
    payload: dict[str, Any] = {
        "study": "s",
        "run_id": "r1",
        "stub": False,
        "seed_sets": ["public"],
        "inputs_fingerprint": "a" * 64,
        "total_results": 2,
        "models": {"A": {"model_id": "a"}},
        "leaderboard": [
            {
                "label": "A",
                "score": 90.0,
                "ci": [80.0, 95.0],
                "n": 2,
                "pass_rate": 0.5,
                "error_total": 0,
                "efficiency": {"gen_tok_per_s": 10.0},
            }
        ],
    }
    payload.update(overrides)
    return json.dumps(payload).encode("utf-8")


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"seed_sets": ["public", "private"]}, "only a public-only run"),
        ({"seed_sets": ["private"]}, "only a public-only run"),
        ({"seed_sets": None}, "only a public-only run"),
        ({"run_id": None}, "not 'r1'"),
        ({"study": "other"}, "belongs to"),
        ({"inputs_fingerprint": None}, "inputs_fingerprint"),
        ({"stub": True}, "incomplete"),
        ({"leaderboard": []}, "no leaderboard rows"),
    ],
)
def test_snapshot_rejects_private_pooled_or_incomplete_payloads(
    overrides: dict[str, Any], message: str
) -> None:
    with pytest.raises(snapshot_tool.SnapshotError, match=message):
        snapshot_tool.build_snapshot(_summary_bytes(**overrides), study="s", run_id="r1")


def test_snapshot_copies_only_aggregate_fields() -> None:
    snapshot, document = snapshot_tool.build_snapshot(
        _summary_bytes(surprises="private prompt text", seeds={"private": [1]}),
        study="s",
        run_id="r1",
    )
    assert set(snapshot) == {"provenance", "leaderboard"}
    assert "private prompt text" not in document
    assert set(snapshot["leaderboard"][0]) == {
        "label",
        "model_id",
        "score",
        "ci",
        "graded_results",
        "pass_rate",
        "errors",
        "gen_tok_per_s",
    }


def test_snapshot_tables_escape_pipes_and_newlines_but_json_keeps_exact_values() -> None:
    label, model_id = "A|B\nC", "org/model|q4\r\n```x"
    raw = _summary_bytes(
        models={label: {"model_id": model_id}},
        leaderboard=[{"label": label, "score": 1.0, "ci": [0.5, 1.5], "n": 2}],
        engine_version="v|1",
    )
    snapshot, document = snapshot_tool.build_snapshot(raw, study="s", run_id="r1")
    table = [line for line in document.splitlines() if line.startswith("| A")]
    assert table == [
        "| A\\|B C | org/model\\|q4 ```x | 1.0 | [0.5, 1.5] | 2 | null | null | null |"
    ]
    # Every table row keeps the header's column count once escaped pipes are ignored.
    for line in document.splitlines():
        if line.startswith("|"):
            cells = re.split(r"(?<!\\)\|", line)[1:-1]
            assert len(cells) in {2, 8}, line
    fence = re.search(r"^(`{3,})json$", document, flags=re.M)
    assert fence is not None and len(fence.group(1)) > 3
    body = document.split(fence.group(0) + "\n", 1)[1].split("\n" + fence.group(1) + "\n", 1)[0]
    parsed = json.loads(body)
    assert parsed == snapshot
    assert parsed["leaderboard"][0]["label"] == label
    assert parsed["leaderboard"][0]["model_id"] == model_id


def test_same_fingerprint_with_a_new_payload_gets_its_own_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _public_run(tmp_path)
    first = snapshot_tool.create_snapshot(tmp_path, "_ci_smoke", "pub1")
    first_text = first.read_text(encoding="utf-8")
    # A relocated checkout re-analysed with --force: same portable fingerprint, but the
    # persisted payload records new source paths, so its SHA-256 differs.
    summary_path = tmp_path / "results/_ci_smoke/analysis/summary.json"
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
    payload["source_files"] = ["/elsewhere/results/_ci_smoke/raw/pub1/results.jsonl"]
    summary_path.write_text(json.dumps(payload), encoding="utf-8")
    second = snapshot_tool.create_snapshot(tmp_path, "_ci_smoke", "pub1")
    assert second != first
    assert second.name.startswith(first.name[: len("public-pub1-") + 16])
    # The earlier immutable snapshot is untouched.
    assert first.read_text(encoding="utf-8") == first_text
