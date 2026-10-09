from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.base import Base
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        database_url="sqlite+pysqlite:///:memory:",
        market_symbol="BTCUSDT",
        market_intervals="1m,5m",
        log_level="WARNING",
    )


@pytest.fixture
def app(test_settings: Settings):
    application = create_app(test_settings)
    Base.metadata.create_all(application.state.engine)
    yield application
    Base.metadata.drop_all(application.state.engine)


@pytest.fixture
def client(app) -> Generator[TestClient, None, None]:
    with TestClient(app) as test_client:
        yield test_client
