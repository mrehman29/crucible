import json
from pathlib import Path

import httpx
from crucible.client import OpenAIClient
from crucible.config import load_model_spec
from suites.s2_tools.generator import generate_tasks
from suites.s2_tools.suite import S2ToolsSuite


def test_mock_transport_is_accepted() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})
    )
    client = OpenAIClient(transport=transport)
    assert client.transport is transport


def test_oracle_via_chat_loop_with_mock_transport() -> None:
    task = generate_tasks(1, 1, {"categories": {"single": 1}})[0]
    call = task.meta["golden"]["calls"][0]
    responses = iter(
        [
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "c1",
                                    "type": "function",
                                    "function": {
                                        "name": call["name"],
                                        "arguments": json.dumps(call["args"]),
                                    },
                                }
                            ]
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            },
            {"choices": [{"delta": {"content": "u000"}, "finish_reason": "stop"}]},
        ]
    )

    def respond(request: httpx.Request) -> httpx.Response:
        payload = next(responses)
        body = f"data: {json.dumps(payload)}\n\ndata: [DONE]\n\n"
        return httpx.Response(
            200, content=body.encode(), headers={"content-type": "text/event-stream"}
        )

    transport = httpx.MockTransport(respond)
    client = OpenAIClient(transport=transport)
    model = load_model_spec(Path(__file__).resolve().parents[3] / "models" / "_mock-a.yaml")
    suite = S2ToolsSuite()
    completion = client.chat_loop(
        model,
        suite.build_messages(task)["messages"],
        suite.build_messages(task)["tools"],
        suite.tool_executor(task),
        max_turns=3,
    )
    assert suite.grade(task, completion).score == 1.0
