"""Persistence for auditable backtest runs and artifacts."""

from datetime import UTC, datetime

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.backtesting.schemas import BacktestConfig, BacktestResult
from app.db.models import BacktestEquityPoint, BacktestFill, BacktestOrder, BacktestRun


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
        session.add(
            BacktestRun(
                id=backtest_id,
                status="running",
                strategy_id=config.strategy_id,
                strategy_code_version="phase4-v1",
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
        run.dataset_end = result.dataset_end
        run.candle_count = result.candle_count
        run.metrics = result.metrics.model_dump(mode="json")
        run.segment_metrics = (
            {key: value.model_dump(mode="json") for key, value in result.segment_metrics.items()}
            if result.segment_metrics
            else None
        )
        run.completed_at = datetime.now(tz=UTC)
        for order in result.orders:
            session.add(
                BacktestOrder(
                    id=order.order_id,
                    backtest_id=result.backtest_id,
                    action=order.action.value,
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
                .order_by(desc(BacktestRun.created_at))
                .offset(offset)
                .limit(limit)
            )
        )

    @staticmethod
    def list_orders(
        session: Session, backtest_id: str, *, offset: int, limit: int
    ) -> list[BacktestOrder]:
        return list(
            session.scalars(
                select(BacktestOrder)
                .where(BacktestOrder.backtest_id == backtest_id)
                .order_by(BacktestOrder.signal_time)
                .offset(offset)
                .limit(limit)
            )
        )

    @staticmethod
    def list_fills(
        session: Session, backtest_id: str, *, offset: int, limit: int
    ) -> list[BacktestFill]:
        return list(
            session.scalars(
                select(BacktestFill)
                .where(BacktestFill.backtest_id == backtest_id)
                .order_by(BacktestFill.execution_time)
                .offset(offset)
                .limit(limit)
            )
        )

    @staticmethod
    def list_equity(
        session: Session, backtest_id: str, *, offset: int, limit: int
    ) -> list[BacktestEquityPoint]:
        return list(
            session.scalars(
                select(BacktestEquityPoint)
                .where(BacktestEquityPoint.backtest_id == backtest_id)
                .order_by(BacktestEquityPoint.time)
                .offset(offset)
                .limit(limit)
            )
        )
