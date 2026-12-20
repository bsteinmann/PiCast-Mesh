import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from picast import __version__
from picast.api.app import create_app
from picast.core.settings import Settings


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(Settings()))


def test_health(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_system_info_reports_hardware(client: TestClient) -> None:
    body = client.get("/api/v1/system/info").json()
    assert body["version"] == __version__
    assert "model" in body["hardware"]
