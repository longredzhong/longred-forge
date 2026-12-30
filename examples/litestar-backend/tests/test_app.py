from litestar.testing import TestClient

from litestar_demo.app import app


def test_index_returns_service_identity() -> None:
    with TestClient(app=app) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {"service": "litestar-backend-demo", "status": "ok"}


def test_health_endpoint_is_available() -> None:
    with TestClient(app=app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}
