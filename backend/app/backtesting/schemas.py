"""Validated backtest configuration and audit records."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.market_data.schemas import CandleData
from app.strategies.schemas import SignalAction

Segment = Literal["full", "training", "testing"]


class BacktestConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    strategy_id: str = Field(min_length=1, max_length=64)
    strategy_parameters: dict[str, object] = Field(default_factory=dict)
    symbol: str = Field(default="BTCUSDT", min_length=3, max_length=32)
    interval: Literal["1m", "5m"] = "1m"
    start: datetime | None = None
    end: datetime | None = None
    limit: int = Field(default=1000, ge=3, le=5000)
    initial_capital: Decimal = Field(default=Decimal("1000"), gt=0, le=Decimal("1000000000"))
    allocation: Decimal = Field(default=Decimal("0.95"), gt=0, le=1)
    commission_rate: Decimal = Field(default=Decimal("0.001"), ge=0, le=Decimal("0.1"))
    slippage_bps: Decimal = Field(default=Decimal("5"), ge=0, le=1000)
    spread_bps: Decimal = Field(default=Decimal("2"), ge=0, le=1000)
    minimum_capital: Decimal = Field(default=Decimal("10"), gt=0)
    split_mode: Literal["full", "70_30"] = "full"

    @model_validator(mode="after")
    def validate_config(self) -> "BacktestConfig":
        if self.start is not None and self.start.tzinfo is None:
            raise ValueError("start must include timezone")
        if self.end is not None and self.end.tzinfo is None:
            raise ValueError("end must include timezone")
        if self.start is not None and self.end is not None and self.start > self.end:
            raise ValueError("start must be before end")
        if self.initial_capital < self.minimum_capital:
            raise ValueError("initial_capital must be at least minimum_capital")
        return self


class OrderStatus(StrEnum):
    FILLED = "FILLED"
    REJECTED = "REJECTED"
    UNFILLED_NO_NEXT_CANDLE = "UNFILLED_NO_NEXT_CANDLE"


class SimulatedOrder(BaseModel):
    segment: Segment = "full"
    order_id: str
    action: SignalAction
    signal_time: datetime
    order_time: datetime
    execution_time: datetime | None
    status: OrderStatus
    reason: str


class SimulatedFill(BaseModel):
    segment: Segment = "full"
    order_id: str
    action: SignalAction
    signal_time: datetime
    order_time: datetime
    execution_time: datetime
    reference_price: Decimal
    execution_price: Decimal
    quantity: Decimal
    notional: Decimal
    commission: Decimal
    estimated_execution_cost: Decimal
    cash_before: Decimal
    cash_after: Decimal
    position_before: Decimal
    position_after: Decimal
    realized_pnl: Decimal | None = None


class EquityPoint(BaseModel):
    segment: Segment = "full"
    time: datetime
    cash: Decimal
    asset_quantity: Decimal
    close_price: Decimal
    equity: Decimal
    drawdown: Decimal = Decimal(0)
    buy_hold_equity: Decimal


class PerformanceMetrics(BaseModel):
    initial_capital: Decimal
    final_equity: Decimal
    net_return: Decimal
    gross_return_for_net_accepted_orders: Decimal
    total_commissions: Decimal
    estimated_spread_slippage_costs: Decimal
    max_drawdown: Decimal
    execution_count: int
    closed_trade_count: int
    win_rate: Decimal | None
    average_gain: Decimal | None
    average_loss: Decimal | None
    profit_factor: Decimal | None
    sharpe_ratio: Decimal | None
    exposure: Decimal
    buy_hold_return: Decimal
    open_position: bool

    @property
    def gross_return_before_costs(self) -> Decimal:
        """Deprecated Python alias for archived Phase 4 audit fixtures."""
        return self.gross_return_for_net_accepted_orders


class BacktestResult(BaseModel):
    backtest_id: str
    status: Literal["completed"] = "completed"
    strategy_id: str
    strategy_config: dict[str, object]
    config_hash: str
    dataset_hash: str
    exchange: str
    symbol: str
    interval: str
    dataset_start: datetime
    testing_start: datetime | None = None
    dataset_end: datetime
    candle_count: int
    candles: list[CandleData]
    metrics: PerformanceMetrics
    segment_metrics: dict[str, PerformanceMetrics] | None = None
    orders: list[SimulatedOrder]
    fills: list[SimulatedFill]
    equity: list[EquityPoint]


class BacktestRunSummary(BaseModel):
    backtest_id: str
    status: str
    strategy_id: str
    symbol: str
    interval: str
    dataset_start: datetime | None
    dataset_end: datetime | None
    metrics: dict[str, object] | None
    error: str | None
    created_at: datetime
    completed_at: datetime | None
