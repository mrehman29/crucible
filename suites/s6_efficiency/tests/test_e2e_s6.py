import httpx
from crucible.mock_backend import MockServerThread
from crucible.schema import Completion
from suites.s6_efficiency.bench import summarize_file
from suites.s6_efficiency.suite import S6EfficiencySuite


def test_mock_backend_uses_assigned_port_8092() -> None:
    with MockServerThread(port=8092) as server:
        response = httpx.get(f"{server.base_url}/models", timeout=5)
        assert response.status_code == 200


def test_s6_suite_and_summary_end_to_end(tmp_path) -> None:
    import json

    suite = S6EfficiencySuite()
    task = suite.generate(7, 1, {"prompt_lengths": [10]})[0]
    completion = Completion(text="DONE", prompt_tokens=10, ttft_s=0.1)
    grade = suite.grade(task, completion)
    assert grade.passed
    row = {
        "suite": "s6_efficiency",
        "model_id": "mock-model-a",
        "model_label": "mock",
        "thinking": False,
        "meta": {"bucket": task.bucket},
        "prompt_tokens": completion.prompt_tokens,
        "completion_tokens": completion.completion_tokens,
        "reasoning_tokens": completion.reasoning_tokens,
        "ttft_s": completion.ttft_s,
        "tok_per_s": completion.tok_per_s,
        "server_stats": completion.server_stats,
        "passed": grade.passed,
    }
    results = tmp_path / "raw" / "results.jsonl"
    results.parent.mkdir()
    results.write_text(json.dumps(row) + "\n")
    out = tmp_path / "derived" / "s6_summary.json"
    summarize_file(results, out)
    assert "crucible.s6_summary/1" in out.read_text()
