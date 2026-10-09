"""Validated strategy contracts."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrategyConfig(BaseModel):
    """Immutable base for reproducible strategy parameters."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class MovingAverageConfig(StrategyConfig):
    fast_period: int = Field(default=9, ge=1, le=1000)
    slow_period: int = Field(default=21, ge=2, le=2000)
    ma_type: Literal["SMA", "EMA"] = "SMA"

    @model_validator(mode="after")
    def validate_periods(self) -> "MovingAverageConfig":
        if self.fast_period >= self.slow_period:
            raise ValueError("fast_period must be less than slow_period")
        return self


class RsiMeanReversionConfig(StrategyConfig):
    rsi_period: int = Field(default=14, ge=1, le=1000)
    oversold: Decimal = Field(default=Decimal(30), ge=0, le=100)
    overbought: Decimal = Field(default=Decimal(70), ge=0, le=100)

    @model_validator(mode="after")
    def validate_thresholds(self) -> "RsiMeanReversionConfig":
        if self.oversold >= self.overbought:
            raise ValueError("oversold must be less than overbought")
        return self


class DonchianBreakoutConfig(StrategyConfig):
    lookback_period: int = Field(default=20, ge=1, le=2000)


class SignalAction(StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class Signal(BaseModel):
    """Analytical event. BUY and SELL do not represent executed orders."""

    model_config = ConfigDict(from_attributes=True)

    strategy_id: str
    strategy_name: str
    strategy_config: dict[str, object]
    config_hash: str
    exchange: str
    symbol: str
    interval: str
    candle_open_time: datetime
    evaluated_at: datetime
    action: SignalAction
    metadata: dict[str, object]


class EvaluationRequest(BaseModel):
    strategy_id: str = Field(min_length=1, max_length=64)
    symbol: str = Field(default="BTCUSDT", min_length=3, max_length=32)
    interval: Literal["1m", "5m"] = "1m"
    parameters: dict[str, object] = Field(default_factory=dict)
    limit: int = Field(default=500, ge=1, le=5000)
    start: datetime | None = None
    end: datetime | None = None

    @model_validator(mode="after")
    def validate_range(self) -> "EvaluationRequest":
        if self.start is not None and self.start.tzinfo is None:
            raise ValueError("start must include timezone")
        if self.end is not None and self.end.tzinfo is None:
            raise ValueError("end must include timezone")
        if self.start is not None and self.end is not None and self.start > self.end:
            raise ValueError("start must be before end")
        return self


class EvaluationResult(BaseModel):
    strategy_id: str
    config_hash: str
    evaluated_candles: int
    gaps: list[dict[str, object]]
    signals: list[Signal]
    latest_signal: Signal | None
    persisted_signals: int
