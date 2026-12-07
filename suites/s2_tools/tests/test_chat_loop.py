import httpx
from crucible.client import OpenAIClient


def test_mock_transport_is_accepted() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})
    )
    client = OpenAIClient(transport=transport)
    assert client.transport is transport
