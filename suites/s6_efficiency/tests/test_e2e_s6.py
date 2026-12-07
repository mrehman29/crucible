import httpx
from crucible.mock_backend import MockServerThread


def test_mock_backend_uses_assigned_port_8092() -> None:
    with MockServerThread(port=8092) as server:
        response = httpx.get(f"{server.base_url}/models", timeout=5)
        assert response.status_code == 200
