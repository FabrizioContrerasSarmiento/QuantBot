from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health_reports_api_and_database() -> None:
    app = create_app(
        Settings(
            database_url="sqlite+pysqlite:///:memory:",
            log_level="WARNING",
            live_trading_enabled=False,
        )
    )

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": True,
        "live_trading_enabled": False,
    }
