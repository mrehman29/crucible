"""S5 checker 2-pass / 2-fail tests and constraint combination witness tests."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

_SUITES_DIR = str(Path(__file__).resolve().parent.parent.parent)
if _SUITES_DIR not in sys.path:
    sys.path.insert(0, _SUITES_DIR)

from s5_ifeval.constraints import CHECKERS  # noqa: E402
from s5_ifeval.suite import S5IFEvalSuite  # noqa: E402

# (checker_id, params, [pass1, pass2], [fail1, fail2])
CHECKER_CASES: list[tuple[str, dict[str, Any], list[str], list[str]]] = [
    (
        "word_count_range",
        {"min_words": 3, "max_words": 5},
        ["one two three", "one two three four five"],
        ["one two", "one two three four five six"],
    ),
    (
        "word_count_exact",
        {"n": 4},
        ["one two three four", "alpha beta gamma delta"],
        ["one two three", "one two three four five"],
    ),
    (
        "sentence_count",
        {"min_sentences": 2, "max_sentences": 3},
        ["First sentence. Second sentence.", "One. Two! Three?"],
        ["Only one sentence.", "One. Two. Three. Four."],
    ),
    (
        "paragraph_count",
        {"n": 2},
        ["First para.\n\nSecond para.", "Alpha.\n\nBeta."],
        ["Single para only.", "One.\n\nTwo.\n\nThree."],
    ),
    (
        "bullet_count_exact",
        {"n": 2},
        ["- first item\n- second item", "* alpha\n* beta"],
        ["- only one", "- one\n- two\n- three"],
    ),
    (
        "numbered_list_count",
        {"n": 2},
        ["1. first item\n2. second item", "1. alpha\n2. beta"],
        ["1. only one", "1. a\n2. b\n3. c"],
    ),
    (
        "no_commas",
        {},
        ["Clean text without punctuation marks.", "Alpha beta gamma."],
        ["Hello, world.", "One, two, three."],
    ),
    (
        "all_lowercase",
        {},
        ["all lowercase words here.", "simple text 123."],
        ["Hello world.", "ALL CAPS"],
    ),
    (
        "all_uppercase_words_max",
        {"max_n": 1},
        ["Only ONE caps word.", "No caps words here."],
        ["TWO CAPS words.", "ONE TWO THREE."],
    ),
    (
        "starts_with",
        {"prefix": "SUMMARY:"},
        ["SUMMARY: done.", "  SUMMARY: ok"],
        ["Summary: wrong case.", "Hello SUMMARY:"],
    ),
    (
        "ends_with",
        {"suffix": "[END]"},
        ["Done [END]", "Line one.\n[END]  "],
        ["Done [END].", "Missing suffix"],
    ),
    (
        "include_keywords",
        {"keywords": ["audit", "baseline"]},
        ["The audit sets a baseline.", "Baseline AUDIT complete."],
        ["Only audit here.", "Neither word appears."],
    ),
    (
        "exclude_keywords",
        {"keywords": ["actually", "basically"]},
        ["Clear and direct text.", "Short summary."],
        ["It is actually simple.", "Basically, yes."],
    ),
    (
        "keyword_frequency",
        {"keyword": "metric", "min_count": 2},
        ["Each metric tracks a metric.", "metric metric metric"],
        ["Only one metric.", "No match here."],
    ),
    (
        "placeholder_count",
        {"n": 2},
        ["Use [name] and [date].", "[a] [b] [c]"],
        ["Only [one].", "No placeholders."],
    ),
    (
        "title_double_angle",
        {},
        ["<<Project Report>>\nBody.", "Intro\n<<Title>>"],
        ["<Single Angle>", "No title here."],
    ),
    (
        "quoted_response",
        {},
        ['"This is quoted."', '  "Another quoted line."  '],
        ['"Missing end quote.', "Not quoted at all."],
    ),
    (
        "section_headers",
        {"n": 2},
        ["SECTION 1\nText.\nSECTION 2\nMore.", "SECTION 1\nA\nSECTION 2\nB"],
        ["SECTION 1\nOnly one.", "Section 1\nLowercase."],
    ),
    (
        "max_chars_per_line",
        {"max_chars": 20},
        ["short line\nanother", "12345678901234567890"],
        ["this line is definitely longer than twenty chars", "ok\n123456789012345678901"],
    ),
    (
        "respond_in_language",
        {"lang": "fr"},
        [
            (
                "le système est fiable et les données sont claires pour tous les utilisateurs "
                "dans le bureau"
            ),
            "nous avons un plan simple et les équipes sont avec nous pour faire le travail",
        ],
        [
            "the system is reliable and the data are clear for all users in the office",
            "el sistema es claro y los datos son útiles para todos los usuarios",
        ],
    ),
]


def test_s5_meta_every_checker_has_two_pass_and_two_fail_cases() -> None:
    """A5 acceptance: every registered checker id has >= 2 passing and >= 2 failing cases."""
    covered = {cid for cid, _, _, _ in CHECKER_CASES}
    assert covered == set(CHECKERS)
    for cid, _, passes, fails in CHECKER_CASES:
        assert len(passes) >= 2, cid
        assert len(fails) >= 2, cid


@pytest.mark.parametrize(("cid", "params", "passes", "fails"), CHECKER_CASES)
def test_s5_checker_pass_and_fail_cases(
    cid: str, params: dict[str, Any], passes: list[str], fails: list[str]
) -> None:
    fn = CHECKERS[cid].fn
    for txt in passes:
        ok, note = fn(txt, params)
        assert ok is True, f"{cid} expected pass on {txt!r}, got {note}"
    for txt in fails:
        ok, note = fn(txt, params)
        assert ok is False, f"{cid} expected fail on {txt!r}, got {note}"


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_s5_generated_constraints_witnesses_pass_and_counts_present(seed: int) -> None:
    """Every generated constraints task has a passing witness; counts {1,2,4,6} present."""
    suite = S5IFEvalSuite()
    tasks = suite.generate(seed, 0, {})
    assert len(tasks) == 210
    con_tasks = [t for t in tasks if t.meta["type"] == "constraints"]
    assert len(con_tasks) == 80
    assert {t.meta["k"] for t in con_tasks} == {1, 2, 4, 6}
    for t in con_tasks:
        witness = t.meta["witness"]
        for c in t.meta["constraints"]:
            ok, note = CHECKERS[c["id"]].fn(witness, c["params"])
            assert ok, f"{t.task_id} witness failed {c['id']}: {note}"
