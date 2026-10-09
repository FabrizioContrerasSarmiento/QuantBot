from app.config import Settings


def test_live_trading_is_disabled_by_default() -> None:
    settings = Settings(database_url="sqlite+pysqlite:///:memory:")

    assert settings.live_trading_enabled is False
