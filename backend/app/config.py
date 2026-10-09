"""Application configuration loaded from environment variables."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the API and persistence layer."""

    model_config = SettingsConfigDict(
        # Support both commands run from the repository root and from backend/.
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        populate_by_name=True,
        extra="ignore",
    )

    app_name: str = Field(default="QuantBot API", validation_alias="APP_NAME")
    app_env: str = Field(default="development", validation_alias="APP_ENV")
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    database_url: str = Field(
        default="postgresql+psycopg://quantbot:quantbot@localhost:5432/quantbot",
        validation_alias="DATABASE_URL",
    )
    live_trading_enabled: bool = Field(default=False, validation_alias="LIVE_TRADING_ENABLED")
    cors_origins: str = Field(default="http://localhost:3000", validation_alias="CORS_ORIGINS")
    market_exchange: str = Field(default="binance", validation_alias="MARKET_EXCHANGE")
    market_symbol: str = Field(default="BTCUSDT", validation_alias="MARKET_SYMBOL")
    market_intervals: str = Field(default="1m,5m", validation_alias="MARKET_INTERVALS")
    market_history_limit: int = Field(default=500, validation_alias="MARKET_HISTORY_LIMIT")
    collector_enabled: bool = Field(default=True, validation_alias="COLLECTOR_ENABLED")

    @property
    def normalized_market_intervals(self) -> tuple[str, ...]:
        return tuple(
            interval.strip() for interval in self.market_intervals.split(",") if interval.strip()
        )

    @property
    def normalized_cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return one cached settings object per process."""

    return Settings()
