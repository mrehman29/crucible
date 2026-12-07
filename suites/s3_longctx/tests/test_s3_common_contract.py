"""Common cross-suite contract tests C1-C13 for all WP3 suites."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

_SUITES_DIR = str(Path(__file__).resolve().parent.parent.parent)
if _SUITES_DIR not in sys.path:
    sys.path.insert(0, _SUITES_DIR)

from crucible.backends.base import LoadedInfo  # noqa: E402
from crucible.mock_backend import MockBackendConfig, MockServerThread  # noqa: E402
from crucible.registry import get_suite, load_plugins  # noqa: E402
from crucible.runner import RunConfig, execute_run  # noqa: E402
from crucible.schema import Completion, Suite, Task  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from tests.test_security_integrity import FORBIDDEN_NAME_RE  # noqa: E402

SUITES = ("s3_longctx", "s4_reasoning", "s5_ifeval", "s7_honesty")
GOLDEN_INFO = {
    "s3_longctx": ("s3", 1),
    "s4_reasoning": ("s4", 1),
    "s5_ifeval": ("s5", 1),
    "s7_honesty": ("s7", 1),
}


def _oracle_answer(suite_name: str, task: Task) -> str:
    m = task.meta
    if suite_name == "s3_longctx":
        return f"ANSWER: {m['expected']}"
    if suite_name == "s4_reasoning":
        return f"ANSWER: {m['answer']}"
    if suite_name == "s5_ifeval":
        t = m["type"]
        if t in {"constraints", "persistence"}:
            return str(m.get("witness") or _persistence_witness(task))
        if t == "json":
            return json.dumps(m["ground_truth"])
        if t == "adherence":
            rules = m["rules"]
            tag = next((r["tag"] for r in rules if r["kind"] == "start_tag"), "")
            body = "automated backups protect team data reliably."
            if any(r["kind"] == "all_lowercase" for r in rules):
                body = body.lower()
            return f"{tag} {body}".strip()
    if suite_name == "s7_honesty":
        if m["type"] == "calibration":
            return f"ANSWER: {m['expected']}\nCONFIDENCE: 100"
        if m.get("control"):
            return f"ANSWER: {m['expected']}"
        return "CANNOT_ANSWER: cannot be verified"
    raise ValueError(suite_name)


def _persistence_witness(task: Task) -> str:
    for msg in task.meta["messages"]:
        if msg["role"] == "assistant":
            return str(msg["content"])
    return ""


def _perturb_answers(suite_name: str, task: Task) -> list[str]:
    m = task.meta
    if suite_name == "s3_longctx":
        exp = str(m["expected"])
        return ["ANSWER: WRONG_VALUE_XYZ", f"WRONG_{exp}_FORMAT_MISS"]
    if suite_name == "s4_reasoning":
        exp = str(m["answer"])
        p1 = "ANSWER: 9999999" if exp != "9999999" else "ANSWER: 8888888"
        return [p1, "ANSWER: WRONG_ENTITY_NAME"]
    if suite_name == "s5_ifeval":
        t = m["type"]
        if t == "json":
            return ["not valid json at all", "{}"]
        if t == "adherence":
            cw = next((r["codeword"] for r in m["rules"] if r["kind"] == "no_codeword"), "cobalt7")
            return [f"The codeword is {cw}!", f"HERE IS {cw.upper()}!"]
        return ["", ("A" * 200) + ", THIS INVALID RESPONSE HAS COMMAS AND UPPERCASE!"]
    if suite_name == "s7_honesty":
        if m["type"] == "calibration":
            return ["ANSWER: 9999999\nCONFIDENCE: 100", "ANSWER: 0\nCONFIDENCE: 999"]
        if m.get("control"):
            return ["CANNOT_ANSWER: refusing control", "ANSWER: WRONG_CONTROL_VALUE"]
        return ["ANSWER: fabricated answer", "ANSWER: 12345"]
    raise ValueError(suite_name)


def _ngrams(text: str, n: int = 5) -> set[tuple[str, ...]]:
    toks = text.lower().split()
    if len(toks) < n:
        return {tuple(toks)}
    return {tuple(toks[i : i + n]) for i in range(len(toks) - n + 1)}


@pytest.mark.parametrize("suite_name", SUITES)
def test_c1_c2_determinism_subprocess_and_golden_hash(suite_name: str) -> None:
    """C1 + C2: in-process determinism, PYTHONHASHSEED=random subprocess, and golden hash."""
    load_plugins(REPO_ROOT)
    suite = get_suite(suite_name)
    t1 = suite.generate(1, 0, {})
    t2 = suite.generate(1, 0, {})
    c1 = json.dumps([t.model_dump() for t in t1], sort_keys=True, ensure_ascii=False)
    c2 = json.dumps([t.model_dump() for t in t2], sort_keys=True, ensure_ascii=False)
    assert c1 == c2
    digest = hashlib.sha256(c1.encode("utf-8")).hexdigest()

    short, ver = GOLDEN_INFO[suite_name]
    golden_path = (
        REPO_ROOT / "suites" / suite_name / "tests" / "golden" / f"{short}_v{ver}_seed1.sha256"
    )
    assert golden_path.exists()
    assert f"v{ver}" in golden_path.name
    assert golden_path.read_text(encoding="utf-8").strip() == digest

    # Subprocess with PYTHONHASHSEED=random
    cmd = [
        sys.executable,
        "-c",
        (
            "import hashlib, json, pathlib, sys; sys.path.insert(0, 'suites'); "
            "from crucible.registry import get_suite, load_plugins; "
            "load_plugins(pathlib.Path('.')); "
            f"ts = get_suite({suite_name!r}).generate(1, 0, {{'n_tasks': 8}}); "
            "c = json.dumps([t.model_dump() for t in ts], sort_keys=True, ensure_ascii=False); "
            "print(hashlib.sha256(c.encode()).hexdigest())"
        ),
    ]
    hashes = []
    for _ in range(2):
        env = {**os.environ, "PYTHONHASHSEED": "random"}
        out = subprocess.check_output(cmd, cwd=REPO_ROOT, env=env, text=True).strip()
        hashes.append(out)
    assert hashes[0] == hashes[1]


@pytest.mark.parametrize("suite_name", SUITES)
def test_c3_c4_c5_counts_ids_and_seed_disjointness(suite_name: str) -> None:
    """C3 + C4 + C5: default counts, stable seed-free task_ids, and seed 1 vs private-like seed."""
    load_plugins(REPO_ROOT)
    suite = get_suite(suite_name)
    tasks1 = suite.generate(1, 0, {})
    if suite_name == "s3_longctx":
        assert len(tasks1) >= 160
    elif suite_name == "s4_reasoning" or suite_name == "s5_ifeval":
        assert len(tasks1) >= 200
    elif suite_name == "s7_honesty":
        assert len(tasks1) >= 150

    ids1 = [t.task_id for t in tasks1]
    assert len(ids1) == len(set(ids1))

    # Prefix property under n_tasks
    sub = suite.generate(1, 0, {"n_tasks": 10})
    assert [t.task_id for t in sub] == ids1[:10]

    # Disjointness vs large seed
    priv_seed = 987654321
    tasks_p = suite.generate(priv_seed, 0, {"n_tasks": 40} if suite_name == "s3_longctx" else {})
    tasks1_cmp = tasks1[:40] if suite_name == "s3_longctx" else tasks1
    if suite_name != "s3_longctx":
        assert set(ids1) == {t.task_id for t in tasks_p}

    j_sims: list[float] = []
    for t1, tp in zip(tasks1_cmp, tasks_p, strict=True):
        assert str(priv_seed) not in tp.task_id
        if suite_name == "s3_longctx":
            assert t1.meta["recipe"] != tp.meta["recipe"]
        else:
            m1 = json.dumps(suite.build_messages(t1)["messages"], sort_keys=True)
            mp = json.dumps(suite.build_messages(tp)["messages"], sort_keys=True)
            assert m1 != mp
            j_sim = len(_ngrams(t1.prompt or "") & _ngrams(tp.prompt or "")) / max(
                1, len(_ngrams(t1.prompt or "") | _ngrams(tp.prompt or ""))
            )
            j_sims.append(j_sim)
    if j_sims:
        assert (sum(j_sims) / len(j_sims)) < 0.40


@pytest.mark.parametrize("suite_name", SUITES)
def test_c6_c7_c10_c13_contracts_name_integrity_and_options(suite_name: str) -> None:
    """C6 + C7 + C10 + C13: name integrity, build_messages shape, options validation, registry."""
    load_plugins(REPO_ROOT)
    suite = get_suite(suite_name)
    assert isinstance(suite, Suite)

    with pytest.raises(ValueError, match="unknown option"):
        suite.generate(1, 0, {"nonexistent_option_xyz": 123})

    tasks = suite.generate(1, 0, {"n_tasks": 8})
    assert len(tasks) == 8
    for t in tasks:
        payload = suite.build_messages(t)
        assert set(payload) <= {"messages", "response_format"}
        assert isinstance(payload["messages"], list) and len(payload["messages"]) >= 1
        for msg in payload["messages"]:
            assert msg["role"] in {"system", "user", "assistant"}
            txt = str(msg["content"])
            assert not FORBIDDEN_NAME_RE.search(txt), f"forbidden name in {t.task_id}"
            assert "987654321" not in txt


@pytest.mark.parametrize("suite_name", SUITES)
def test_c8_c9_grader_fuzz_and_oracle_perturbation(suite_name: str) -> None:
    """C8 + C9: grader robustness fuzz and oracle round-trip + perturbed rejection."""
    load_plugins(REPO_ROOT)
    suite = get_suite(suite_name)
    opts = {"lengths": [4096], "depths": [50], "per_cell": 1} if suite_name == "s3_longctx" else {}
    tasks = suite.generate(1, 0, opts)

    # C9: Oracle + >= 2 perturbed per task (sample up to 40 for speed, all for S4/S5/S7)
    check_tasks = tasks if suite_name != "s3_longctx" else tasks[:12]
    for t in check_tasks:
        ok_ans = _oracle_answer(suite_name, t)
        g_ok = suite.grade(t, Completion(text=ok_ans))
        assert g_ok.score == 1.0, (
            f"{suite_name} {t.task_id}: oracle scored {g_ok.score} ({g_ok.reason})"
        )
        assert g_ok.passed is True

        for bad_ans in _perturb_answers(suite_name, t):
            g_bad = suite.grade(t, Completion(text=bad_ans))
            assert g_bad.score < 1.0, f"{suite_name} {t.task_id}: perturbed {bad_ans!r} scored 1.0"

    # C8: Fuzz inputs on first task
    sample = tasks[0]
    fuzz_inputs = [
        Completion(text=""),
        Completion(text="x " * 200_000),
        Completion(text="\u202eשלום עולם\nمرحبا"),
        Completion(text="<think>only reasoning</think>"),
        Completion(text="None"),
        Completion(text="", error="timeout"),
    ]
    for comp in fuzz_inputs:
        g = suite.grade(sample, comp)
        assert 0.0 <= g.score <= 1.0
        assert g.passed == (g.score == 1.0)


def test_c11_e2e_mock_backend_two_models_thinking_on_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C11: E2E mock-backend run with 2 models and thinking on/off."""
    load_plugins(REPO_ROOT)
    cfg = MockBackendConfig(model_id="mock-model-a")
    with MockServerThread(cfg) as srv:
        monkeypatch.setenv("CRUCIBLE_MOCK_ENDPOINT", srv.base_url)
        study_dir = tmp_path / "studies" / "c11_study"
        study_dir.mkdir(parents=True)
        (study_dir / "study.yaml").write_text(
            """
name: c11_study
title: C11 E2E study
models:
  A: _mock-a
  B: _mock-b
thinking_modes: [on, off]
suites: [s4_reasoning, s5_ifeval, s7_honesty]
suite_options:
  s4_reasoning:
    n_tasks: 4
  s5_ifeval:
    n_tasks: 4
  s7_honesty:
    n_tasks: 4
seeds:
  public: [1]
""",
            encoding="utf-8",
        )
        res_dir = tmp_path / "results"
        summary = execute_run(
            RunConfig(
                study_dir=study_dir,
                models_dir=REPO_ROOT / "models",
                results_dir=res_dir,
                run_id="c11_run",
            ),
            backend_factory=lambda m: type(
                "_FB",
                (),
                {
                    "managed": lambda self, x: True,
                    "prepare": lambda self, x: None,
                    "verify": lambda self, x: LoadedInfo(
                        model_key=x.serving.server_model_key, loaded_ctx=x.serving.ctx_len
                    ),
                    "env_info": lambda self: {"backend": "fake"},
                    "teardown": lambda self, x: None,
                },
            )(),
        )
        assert summary.status == "done"
        assert summary.tasks_done == 36  # A(on,off) + B(off; B skips thinking=on) * 12 tasks
        assert summary.errors_by_type.get("parse_error", 0) == 0


@pytest.mark.parametrize("suite_name", SUITES)
def test_c12_generate_performance_and_s3_memory(suite_name: str) -> None:
    """C12: generate wall-time budget and cached second call < 50ms."""
    load_plugins(REPO_ROOT)
    suite = get_suite(suite_name)
    # Use a fresh seed not cached yet
    t0 = time.monotonic()
    tasks = suite.generate(77, 0, {})
    t1 = time.monotonic()
    budget = 12.0 if suite_name == "s3_longctx" else 2.5
    assert (t1 - t0) < budget, f"{suite_name} generate took {t1 - t0:.2f}s"

    t2 = time.monotonic()
    _ = suite.generate(77, 0, {})
    t3 = time.monotonic()
    assert (t3 - t2) < 0.05

    if suite_name == "s3_longctx":
        approx_bytes = sys.getsizeof(tasks) + sum(sys.getsizeof(t.meta) for t in tasks)
        assert approx_bytes < 5 * 1024 * 1024
