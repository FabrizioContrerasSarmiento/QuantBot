"""Boundaries between analytical signals, risk decisions and future execution."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BotState(StrEnum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    PAUSED = "paused"
    ERROR = "error"


class MarketScope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    exchange: str = Field(min_length=1, max_length=32)
    symbol: str = Field(min_length=3, max_length=32)
    interval: Literal["1m", "5m"]


class RiskLimits(BaseModel):
    """Proposed limits. They are not enforced until a Phase 6 risk service exists."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_exposure_fraction: Decimal = Field(gt=0, le=1)
    max_order_notional: Decimal = Field(gt=0)
    max_daily_loss: Decimal = Field(gt=0)


class BotConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    market: MarketScope
    strategy_id: str = Field(min_length=1, max_length=64)
    strategy_parameters: dict[str, object] = Field(default_factory=dict)
    risk_limits: RiskLimits


class ConnectionSnapshot(BaseModel):
    state: str
    last_message_at: datetime | None = None
    last_error: str | None = None


class BotSnapshot(BaseModel):
    """Observed state, separate from the collector's connection state."""

    state: BotState = BotState.STOPPED
    market: MarketScope
    configuration: BotConfiguration | None = None
    connection: ConnectionSnapshot
    last_activity_at: datetime | None = None
    last_error: str | None = None


class SignalReference(BaseModel):
    """A signal is an input to risk assessment, never an order."""

    signal_id: int = Field(gt=0)
    strategy_id: str
    candle_open_time: datetime
    action: Literal["BUY", "SELL"]


class RiskDecision(BaseModel):
    signal: SignalReference
    verdict: Literal["allow", "block"]
    reason: str = Field(min_length=1)
    decided_at: datetime


class DecisionRecord(BaseModel):
    """Journal record; no execution can be represented as having occurred."""

    risk: RiskDecision
    execution_state: Literal["not_requested"] = "not_requested"


class ErrorRecord(BaseModel):
    occurred_at: datetime
    component: str = Field(min_length=1)
    message: str = Field(min_length=1)
