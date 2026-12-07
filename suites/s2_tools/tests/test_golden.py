import json
from pathlib import Path

from crucible.schema import Completion
from suites.s2_tools.generator import generate_tasks
from suites.s2_tools.grader import grade_completion


def test_handwritten_golden_traces_are_present_and_pinned() -> None:
    traces = sorted((Path(__file__).parent / "golden").glob("*.json"))
    assert len(traces) >= 3
    for trace in traces:
        payload = json.loads(trace.read_text())
        assert {
            "name",
            "category",
            "messages",
            "text",
            "expected_score",
            "counters",
        } <= payload.keys()
        task = generate_tasks(1, 1, {"categories": {payload["category"]: 1}})[0]
        grade = grade_completion(
            task, Completion(text=payload["text"], messages=payload["messages"])
        )
        assert grade.score == payload["expected_score"]
        for key, value in payload["counters"].items():
            assert grade.detail["counters"][key] == value
