"""Normalized market-data contracts."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SUPPORTED_INTERVALS = {"1m": 60_000, "5m": 300_000, "1h": 3_600_000, "4h": 14_400_000}


def utc_from_milliseconds(value: int) -> datetime:
    """Convert Unix milliseconds to an aware UTC datetime."""

    return datetime.fromtimestamp(value / 1000, tz=UTC)


class CandleData(BaseModel):
    """Exchange-neutral OHLCV candle."""

    model_config = ConfigDict(from_attributes=True)

    exchange: str = Field(min_length=1, max_length=32)
    symbol: str = Field(min_length=1, max_length=32)
    interval: str
    open_time: datetime
    close_time: datetime
    open: Decimal = Field(max_digits=28, decimal_places=10, ge=0)
    high: Decimal = Field(max_digits=28, decimal_places=10, ge=0)
    low: Decimal = Field(max_digits=28, decimal_places=10, ge=0)
    close: Decimal = Field(max_digits=28, decimal_places=10, ge=0)
    volume: Decimal = Field(max_digits=28, decimal_places=10, ge=0)
    is_closed: bool

    @field_validator("interval")
    @classmethod
    def validate_interval(cls, value: str) -> str:
        if value not in SUPPORTED_INTERVALS:
            raise ValueError(f"Unsupported interval: {value}")
        return value

    @field_validator("open_time", "close_time")
    @classmethod
    def validate_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("Timestamp must be timezone-aware")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_ohlcv(self) -> "CandleData":
        if self.close_time <= self.open_time:
            raise ValueError("close_time must be after open_time")
        if self.close_time >= self.open_time + timedelta(
            milliseconds=SUPPORTED_INTERVALS[self.interval]
        ):
            raise ValueError("close_time must precede the next candle open")
        if self.high < max(self.open, self.close):
            raise ValueError("high must be at least open and close")
        if self.low > min(self.open, self.close):
            raise ValueError("low must be at most open and close")
        if self.low > self.high:
            raise ValueError("low cannot exceed high")
        return self


class CollectorStatusData(BaseModel):
    """Status published by collector and API."""

    model_config = ConfigDict(from_attributes=True)

    exchange: str
    symbol: str
    interval: str
    state: str
    reconnect_attempt: int = 0
    last_message_at: datetime | None = None
    last_error: str | None = None
    updated_at: datetime | None = None
