import json
from pathlib import Path


def test_handwritten_golden_traces_are_present_and_pinned() -> None:
    traces = sorted((Path(__file__).parent / "golden").glob("*.json"))
    assert len(traces) >= 3
    for trace in traces:
        payload = json.loads(trace.read_text())
        assert "name" in payload and "expected_score" in payload
