"""Initial persistence models."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SystemMetadata(Base):
    """Stores the installation marker for the QuantBot database."""

    __tablename__ = "system_metadata"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AutomationEvent(Base):
    """Append-only decision/error journal; events do not imply executed orders."""

    __tablename__ = "automation_events"
    __table_args__ = (
        Index("ix_automation_events_created", "created_at"),
        Index("ix_automation_events_signal", "signal_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    signal_id: Mapped[int | None] = mapped_column(
        ForeignKey("strategy_signals.id"), nullable=True
    )
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class EdgeExperiment(Base):
    """Immutable inputs and candle snapshot; completed analysis is retained even if negative."""

    __tablename__ = "edge_experiments"
    __table_args__ = (
        Index("ix_edge_experiments_created", "created_at"),
        Index("ix_edge_experiments_dataset", "strategy_id", "dataset_hash"),
        Index(
            "ix_edge_experiments_oos_market",
            "exchange",
            "symbol",
            "interval",
            "oos_start",
            "oos_end",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False)
    config: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    dataset_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evaluated_dataset_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    exchange: Mapped[str | None] = mapped_column(String(32), nullable=True)
    symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    interval: Mapped[str | None] = mapped_column(String(8), nullable=True)
    oos_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    oos_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    candle_snapshot: Mapped[list[dict[str, object]] | None] = mapped_column(JSON, nullable=True)
    code_version: Mapped[str] = mapped_column(String(64), nullable=False)
    code_provenance: Mapped[str] = mapped_column(String(24), nullable=False)
    result: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MarketCandle(Base):
    """One exchange OHLCV candle, open or confirmed."""

    __tablename__ = "market_candles"
    __table_args__ = (
        UniqueConstraint(
            "exchange", "symbol", "interval", "open_time", name="uq_market_candles_key"
        ),
        Index("ix_market_candles_history", "exchange", "symbol", "interval", "open_time"),
        Index("ix_market_candles_close_time", "symbol", "interval", "close_time"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    exchange: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    interval: Mapped[str] = mapped_column(String(8), nullable=False)
    open_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    close_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    open: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    high: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    low: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    volume: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    is_closed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class HistoricalCandleImport(Base):
    """Verified source manifest for an immutable monthly Binance archive."""

    __tablename__ = "historical_candle_imports"
    __table_args__ = (UniqueConstraint("source_url", name="uq_historical_import_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_url: Mapped[str] = mapped_column(String(300), nullable=False)
    checksum_url: Mapped[str | None] = mapped_column(String(320), nullable=True)
    archive_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    checksum_verified: Mapped[bool] = mapped_column(Boolean, nullable=False)
    exchange: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    interval: Mapped[str] = mapped_column(String(8), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    candle_count: Mapped[int] = mapped_column(Integer, nullable=False)
    first_open: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_close: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class MarketCollectorStatus(Base):
    """Latest persisted collector state per market stream."""

    __tablename__ = "market_collector_status"

    exchange: Mapped[str] = mapped_column(String(32), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    interval: Mapped[str] = mapped_column(String(8), primary_key=True)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    reconnect_attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class StrategySignal(Base):
    """Persisted actionable analytical signal. It is never an order."""

    __tablename__ = "strategy_signals"
    __table_args__ = (
        UniqueConstraint(
            "strategy_id",
            "config_hash",
            "exchange",
            "symbol",
            "interval",
            "candle_open_time",
            name="uq_strategy_signals_evaluation",
        ),
        Index(
            "ix_strategy_signals_query",
            "strategy_id",
            "symbol",
            "interval",
            "candle_open_time",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_name: Mapped[str] = mapped_column(String(120), nullable=False)
    strategy_config: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    exchange: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    interval: Mapped[str] = mapped_column(String(8), nullable=False)
    candle_open_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    action: Mapped[str] = mapped_column(String(4), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    signal_metadata: Mapped[dict[str, object]] = mapped_column("metadata", JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class StrategySignalRevision(Base):
    """Previous version of a signal changed by corrected market history."""

    __tablename__ = "strategy_signal_revisions"
    __table_args__ = (Index("ix_signal_revisions_signal", "signal_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    signal_id: Mapped[int] = mapped_column(
        ForeignKey("strategy_signals.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(4), nullable=False)
    signal_metadata: Mapped[dict[str, object]] = mapped_column("metadata", JSON, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    replaced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    reason: Mapped[str] = mapped_column(String(32), nullable=False, default="reevaluation")


class BacktestRun(Base):
    """Auditable backtest configuration, dataset identity and metrics."""

    __tablename__ = "backtest_runs"
    __table_args__ = (Index("ix_backtest_runs_created", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_code_version: Mapped[str] = mapped_column(String(64), nullable=False)
    code_provenance: Mapped[str] = mapped_column(String(24), nullable=False, default="unknown")
    run_config: Mapped[dict[str, object]] = mapped_column("config", JSON, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    dataset_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    exchange: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    interval: Mapped[str] = mapped_column(String(8), nullable=False)
    dataset_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dataset_full_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    testing_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    snapshot_status: Mapped[str] = mapped_column(String(24), nullable=False, default="unavailable")
    dataset_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    candle_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    metrics: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    segment_metrics: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BacktestOrder(Base):
    """Every actionable simulated order, including rejections and unfilled orders."""

    __tablename__ = "backtest_orders"
    __table_args__ = (
        Index("ix_backtest_orders_run_time", "backtest_id", "signal_time"),
        UniqueConstraint("backtest_id", "id", name="uq_backtest_order_run_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    backtest_id: Mapped[str] = mapped_column(
        ForeignKey("backtest_runs.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(4), nullable=False)
    segment: Mapped[str] = mapped_column(String(8), nullable=False, default="full")
    signal_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    order_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    execution_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(String(200), nullable=False)


class BacktestFill(Base):
    """One complete simulated fill; never an exchange execution."""

    __tablename__ = "backtest_fills"
    __table_args__ = (
        Index("ix_backtest_fills_run_time", "backtest_id", "execution_time"),
        ForeignKeyConstraint(
            ["backtest_id", "order_id"],
            ["backtest_orders.backtest_id", "backtest_orders.id"],
            name="fk_backtest_fill_order_same_run",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    backtest_id: Mapped[str] = mapped_column(
        ForeignKey("backtest_runs.id", ondelete="CASCADE"), nullable=False
    )
    order_id: Mapped[str] = mapped_column(
        ForeignKey("backtest_orders.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    action: Mapped[str] = mapped_column(String(4), nullable=False)
    segment: Mapped[str] = mapped_column(String(8), nullable=False, default="full")
    signal_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    order_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    execution_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reference_price: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    execution_price: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    notional: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    commission: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    estimated_execution_cost: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    cash_before: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    cash_after: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    position_before: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    position_after: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    realized_pnl: Mapped[Decimal | None] = mapped_column(Numeric(38, 18), nullable=True)


class BacktestEquityPoint(Base):
    """Mark-to-market state after each evaluated candle closes."""

    __tablename__ = "backtest_equity_points"
    __table_args__ = (
        UniqueConstraint("backtest_id", "time", name="uq_backtest_equity_run_time"),
        Index("ix_backtest_equity_run_time", "backtest_id", "time"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    backtest_id: Mapped[str] = mapped_column(
        ForeignKey("backtest_runs.id", ondelete="CASCADE"), nullable=False
    )
    time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    segment: Mapped[str] = mapped_column(String(8), nullable=False, default="full")
    cash: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    asset_quantity: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    close_price: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    equity: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    drawdown: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    buy_hold_equity: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)


class BacktestCandle(Base):
    """Immutable OHLCV snapshot actually supplied to a backtest run."""

    __tablename__ = "backtest_candles"
    __table_args__ = (
        UniqueConstraint("backtest_id", "sequence", name="uq_backtest_candle_sequence"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    backtest_id: Mapped[str] = mapped_column(
        ForeignKey("backtest_runs.id", ondelete="CASCADE"), nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    exchange: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    interval: Mapped[str] = mapped_column(String(8), nullable=False)
    open_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    close_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    open: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    high: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    low: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    volume: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    is_closed: Mapped[bool] = mapped_column(Boolean, nullable=False)
