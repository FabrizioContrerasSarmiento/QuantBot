"""Persistence for auditable backtest runs and artifacts."""

import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.backtesting.schemas import BacktestConfig, BacktestResult
from app.db.models import (
    BacktestCandle,
    BacktestEquityPoint,
    BacktestFill,
    BacktestOrder,
    BacktestRun,
)
from app.research_policy import HOLDOUT_START


def code_identity() -> tuple[str, str]:
    """Return (version, provenance); a supplied SHA is a declaration, not proof."""
    supplied = os.environ.get("QUANTBOT_CODE_VERSION", "")
    if re.fullmatch(r"[0-9a-fA-F]{40}", supplied):
        return supplied.lower(), "declared"
    root = Path(__file__).resolve().parents[3]
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
            timeout=3,
        ).stdout.strip()
        dirty = subprocess.run(
            [
                "git",
                "status",
                "--porcelain",
                "--untracked-files=normal",
                "--",
                "backend/app",
                "backend/alembic",
                "backend/alembic.ini",
                "backend/Dockerfile",
                "backend/requirements.txt",
                "frontend/app",
                "frontend/public",
                "frontend/next.config.ts",
                "frontend/Dockerfile",
                "frontend/package.json",
                "frontend/package-lock.json",
                "infra/docker-compose.yml",
            ],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
            timeout=3,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unavailable", "unknown"
    if len(commit) != 40:
        return "unavailable", "unknown"
    return (commit + "-dirty", "dirty") if dirty else (commit, "verified_checkout")


def code_version() -> str:
    return code_identity()[0]


class BacktestRepository:
    def create_running(
        self,
        session: Session,
        *,
        backtest_id: str,
        config: BacktestConfig,
        config_hash: str,
        resolved_parameters: dict[str, object],
        exchange: str,
    ) -> None:
        values = config.model_dump(mode="json")
        values["strategy_parameters"] = resolved_parameters
        version, provenance = code_identity()
        session.add(
            BacktestRun(
                id=backtest_id,
                status="running",
                strategy_id=config.strategy_id,
                strategy_code_version=version,
                code_provenance=provenance,
                run_config=values,
                config_hash=config_hash,
                exchange=exchange,
                symbol=config.symbol.upper(),
                interval=config.interval,
            )
        )
        session.commit()

    def complete(self, session: Session, result: BacktestResult) -> None:
        run = session.get(BacktestRun, result.backtest_id)
        if run is None:
            raise ValueError("backtest run does not exist")
        run.status = "completed"
        run.dataset_hash = result.dataset_hash
        run.dataset_start = result.dataset_start
        run.dataset_full_start = result.dataset_start
        run.testing_start = result.testing_start
        run.snapshot_status = "available"
        run.dataset_end = result.dataset_end
        run.candle_count = result.candle_count
        run.metrics = result.metrics.model_dump(mode="json")
        run.segment_metrics = (
            {key: value.model_dump(mode="json") for key, value in result.segment_metrics.items()}
            if result.segment_metrics
            else None
        )
        run.completed_at = datetime.now(tz=UTC)
        for sequence, candle in enumerate(result.candles):
            session.add(
                BacktestCandle(
                    backtest_id=result.backtest_id,
                    sequence=sequence,
                    exchange=candle.exchange,
                    symbol=candle.symbol,
                    interval=candle.interval,
                    open_time=candle.open_time,
                    close_time=candle.close_time,
                    open=candle.open,
                    high=candle.high,
                    low=candle.low,
                    close=candle.close,
                    volume=candle.volume,
                    is_closed=candle.is_closed,
                )
            )
        for order in result.orders:
            session.add(
                BacktestOrder(
                    id=order.order_id,
                    backtest_id=result.backtest_id,
                    action=order.action.value,
                    segment=order.segment,
                    signal_time=order.signal_time,
                    order_time=order.order_time,
                    execution_time=order.execution_time,
                    status=order.status.value,
                    reason=order.reason,
                )
            )
        session.flush()
        for fill in result.fills:
            session.add(
                BacktestFill(
                    backtest_id=result.backtest_id,
                    order_id=fill.order_id,
                    action=fill.action.value,
                    segment=fill.segment,
                    signal_time=fill.signal_time,
                    order_time=fill.order_time,
                    execution_time=fill.execution_time,
                    reference_price=fill.reference_price,
                    execution_price=fill.execution_price,
                    quantity=fill.quantity,
                    notional=fill.notional,
                    commission=fill.commission,
                    estimated_execution_cost=fill.estimated_execution_cost,
                    cash_before=fill.cash_before,
                    cash_after=fill.cash_after,
                    position_before=fill.position_before,
                    position_after=fill.position_after,
                    realized_pnl=fill.realized_pnl,
                )
            )
        for point in result.equity:
            session.add(
                BacktestEquityPoint(
                    backtest_id=result.backtest_id,
                    time=point.time,
                    segment=point.segment,
                    cash=point.cash,
                    asset_quantity=point.asset_quantity,
                    close_price=point.close_price,
                    equity=point.equity,
                    drawdown=point.drawdown,
                    buy_hold_equity=point.buy_hold_equity,
                )
            )
        session.commit()

    def fail(self, session: Session, backtest_id: str, error: str) -> None:
        run = session.get(BacktestRun, backtest_id)
        if run is not None:
            run.status = "error"
            run.error = error[:1000]
            run.completed_at = datetime.now(tz=UTC)
            session.commit()

    @staticmethod
    def get(session: Session, backtest_id: str) -> BacktestRun | None:
        return session.get(BacktestRun, backtest_id)

    @staticmethod
    def list_runs(session: Session, *, offset: int, limit: int) -> list[BacktestRun]:
        return list(
            session.scalars(
                select(BacktestRun)
                .where(
                    (BacktestRun.dataset_end < HOLDOUT_START)
                    | (BacktestRun.dataset_end.is_(None) & BacktestRun.metrics.is_(None))
                )
                .order_by(desc(BacktestRun.created_at))
                .offset(offset)
                .limit(limit)
            )
        )

    @staticmethod
    def list_orders(
        session: Session, backtest_id: str, *, offset: int, limit: int, segment: str | None = None
    ) -> list[BacktestOrder]:
        return list(
            session.scalars(
                select(BacktestOrder)
                .where(BacktestOrder.backtest_id == backtest_id)
                .where(BacktestOrder.segment == segment if segment else True)
                .order_by(BacktestOrder.signal_time, BacktestOrder.id)
                .offset(offset)
                .limit(limit)
            )
        )

    @staticmethod
    def list_fills(
        session: Session, backtest_id: str, *, offset: int, limit: int, segment: str | None = None
    ) -> list[BacktestFill]:
        return list(
            session.scalars(
                select(BacktestFill)
                .where(BacktestFill.backtest_id == backtest_id)
                .where(BacktestFill.segment == segment if segment else True)
                .order_by(BacktestFill.execution_time, BacktestFill.id)
                .offset(offset)
                .limit(limit)
            )
        )

    @staticmethod
    def list_equity(
        session: Session, backtest_id: str, *, offset: int, limit: int, segment: str | None = None
    ) -> list[BacktestEquityPoint]:
        return list(
            session.scalars(
                select(BacktestEquityPoint)
                .where(BacktestEquityPoint.backtest_id == backtest_id)
                .where(BacktestEquityPoint.segment == segment if segment else True)
                .order_by(BacktestEquityPoint.time, BacktestEquityPoint.id)
                .offset(offset)
                .limit(limit)
            )
        )

    @staticmethod
    def list_candles(
        session: Session, backtest_id: str, *, offset: int, limit: int
    ) -> list[BacktestCandle]:
        return list(
            session.scalars(
                select(BacktestCandle)
                .where(BacktestCandle.backtest_id == backtest_id)
                .order_by(BacktestCandle.sequence)
                .offset(offset)
                .limit(limit)
            )
        )
