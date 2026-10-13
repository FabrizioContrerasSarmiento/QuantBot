"""Bounded FastAPI interface for historical backtests."""

from datetime import UTC, datetime
from threading import BoundedSemaphore
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import ValidationError

from app.backtesting.engine import BacktestEngine
from app.backtesting.repository import BacktestRepository
from app.backtesting.schemas import BacktestConfig
from app.db.models import (
    BacktestCandle,
    BacktestEquityPoint,
    BacktestFill,
    BacktestOrder,
    BacktestRun,
    MarketCandle,
)
from app.market_data.repository import CandleRepository
from app.market_data.schemas import CandleData
from app.research_policy import (
    HOLDOUT_START,
    LAST_DEVELOPMENT_CLOSE,
    check_research_candles,
    check_research_period,
)
from app.strategies.registry import registry

router = APIRouter(prefix="/api/backtests", tags=["backtests"])
repository = BacktestRepository()
candle_repository = CandleRepository()
engine = BacktestEngine()
run_slot = BoundedSemaphore(value=1)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _candle_data(candle: MarketCandle) -> CandleData:
    return CandleData(
        exchange=candle.exchange,
        symbol=candle.symbol,
        interval=candle.interval,
        open_time=_utc(candle.open_time),
        close_time=_utc(candle.close_time),
        open=candle.open,
        high=candle.high,
        low=candle.low,
        close=candle.close,
        volume=candle.volume,
        is_closed=candle.is_closed,
    )


def _run_payload(run: BacktestRun) -> dict[str, object]:
    def present_metrics(values: dict[str, object] | None) -> dict[str, object] | None:
        if values is None:
            return None
        result = dict(values)
        legacy = result.pop("gross_return_before_costs", None)
        if legacy is not None:
            result["gross_return_for_net_accepted_orders"] = legacy
        return result

    full_start = _utc(run.dataset_full_start).isoformat() if run.dataset_full_start else None
    testing_start = _utc(run.testing_start).isoformat() if run.testing_start else None
    dataset_end = _utc(run.dataset_end).isoformat() if run.dataset_end else None
    periods = (
        {
            "dataset": {"start": full_start, "end_inclusive": dataset_end},
            "warmup": (
                {"start": full_start, "end_exclusive": testing_start} if testing_start else None
            ),
            "training": (
                {"start": full_start, "end_exclusive": testing_start} if testing_start else None
            ),
            "testing": (
                {"start": testing_start, "end_inclusive": dataset_end} if testing_start else None
            ),
        }
        if full_start
        else None
    )

    return {
        "backtest_id": run.id,
        "status": run.status,
        "strategy_id": run.strategy_id,
        "strategy_code_version": run.strategy_code_version,
        "code_provenance": run.code_provenance,
        "config": run.run_config,
        "config_hash": run.config_hash,
        "dataset_hash": run.dataset_hash,
        "exchange": run.exchange,
        "symbol": run.symbol,
        "interval": run.interval,
        "dataset_start": _utc(run.dataset_start).isoformat() if run.dataset_start else None,
        "dataset_full_start": full_start,
        "testing_start": testing_start,
        "periods": periods,
        "snapshot_status": run.snapshot_status,
        "dataset_end": _utc(run.dataset_end).isoformat() if run.dataset_end else None,
        "candle_count": run.candle_count,
        "metrics": present_metrics(run.metrics),
        "segment_metrics": (
            {key: present_metrics(value) for key, value in run.segment_metrics.items()}
            if run.segment_metrics
            else None
        ),
        "error": run.error,
        "created_at": _utc(run.created_at).isoformat(),
        "completed_at": _utc(run.completed_at).isoformat() if run.completed_at else None,
    }


def _require_development_run(run: BacktestRun) -> None:
    if run.dataset_end is not None and _utc(run.dataset_end) >= HOLDOUT_START:
        raise HTTPException(status_code=403, detail="research holdout backtest cannot be accessed")
    if run.metrics is not None and run.dataset_end is None:
        raise HTTPException(status_code=403, detail="backtest period cannot be verified")


def _order_payload(order: BacktestOrder) -> dict[str, object]:
    return {
        "order_id": order.id,
        "action": order.action,
        "segment": order.segment,
        "signal_time": _utc(order.signal_time).isoformat(),
        "order_time": _utc(order.order_time).isoformat(),
        "execution_time": _utc(order.execution_time).isoformat() if order.execution_time else None,
        "status": order.status,
        "reason": order.reason,
    }


def _fill_payload(fill: BacktestFill) -> dict[str, object]:
    return {
        "order_id": fill.order_id,
        "action": fill.action,
        "segment": fill.segment,
        "signal_time": _utc(fill.signal_time).isoformat(),
        "order_time": _utc(fill.order_time).isoformat(),
        "execution_time": _utc(fill.execution_time).isoformat(),
        "reference_price": str(fill.reference_price),
        "execution_price": str(fill.execution_price),
        "quantity": str(fill.quantity),
        "notional": str(fill.notional),
        "commission": str(fill.commission),
        "estimated_execution_cost": str(fill.estimated_execution_cost),
        "cash_before": str(fill.cash_before),
        "cash_after": str(fill.cash_after),
        "position_before": str(fill.position_before),
        "position_after": str(fill.position_after),
        "realized_pnl": str(fill.realized_pnl) if fill.realized_pnl is not None else None,
    }


def _equity_payload(point: BacktestEquityPoint) -> dict[str, object]:
    return {
        "time": _utc(point.time).isoformat(),
        "segment": point.segment,
        "cash": str(point.cash),
        "asset_quantity": str(point.asset_quantity),
        "close_price": str(point.close_price),
        "equity": str(point.equity),
        "drawdown": str(point.drawdown),
        "buy_hold_equity": str(point.buy_hold_equity),
    }


def _candle_payload(candle: BacktestCandle) -> dict[str, object]:
    return {
        "sequence": candle.sequence,
        "exchange": candle.exchange,
        "symbol": candle.symbol,
        "interval": candle.interval,
        "open_time": _utc(candle.open_time).isoformat(),
        "close_time": _utc(candle.close_time).isoformat(),
        "open": str(candle.open),
        "high": str(candle.high),
        "low": str(candle.low),
        "close": str(candle.close),
        "volume": str(candle.volume),
        "is_closed": candle.is_closed,
    }


def _selected_segment(run: BacktestRun, segment: str | None) -> str:
    selected = segment or ("testing" if run.run_config.get("split_mode") == "70_30" else "full")
    if selected == "full" and run.run_config.get("split_mode") == "70_30":
        raise HTTPException(status_code=422, detail="split runs have training and testing segments")
    if selected != "full" and run.run_config.get("split_mode") != "70_30":
        raise HTTPException(status_code=422, detail="full runs have no split segments")
    return selected


@router.get("")
def list_backtests(
    request: Request,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, object]:
    with request.app.state.session_factory() as session:
        rows = repository.list_runs(session, offset=offset, limit=limit)
        return {"runs": [_run_payload(row) for row in rows], "offset": offset, "limit": limit}


@router.post("/run")
def run_backtest(config: BacktestConfig, request: Request) -> dict[str, object]:
    if not run_slot.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Another backtest is running")
    backtest_id = str(uuid4())
    settings = request.app.state.settings
    created = False
    try:
        check_research_period(config.start, config.end)
        try:
            strategy = registry.create(config.strategy_id, config.strategy_parameters)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Unknown strategy") from error
        except ValidationError as error:
            raise HTTPException(
                status_code=422, detail=error.errors(include_context=False)
            ) from error
        _, config_hash = engine.config_identity(config, strategy)
        with request.app.state.session_factory() as session:
            repository.create_running(
                session,
                backtest_id=backtest_id,
                config=config,
                config_hash=config_hash,
                resolved_parameters=strategy.config_values,
                exchange=settings.market_exchange,
            )
            created = True
            rows = candle_repository.list_candles(
                session,
                exchange=settings.market_exchange,
                symbol=config.symbol,
                interval=config.interval,
                limit=config.limit,
                start=_utc(config.start) if config.start else None,
                end=min(_utc(config.end), LAST_DEVELOPMENT_CLOSE)
                if config.end
                else LAST_DEVELOPMENT_CLOSE,
                closed_only=True,
            )
            selected_candles = [_candle_data(row) for row in rows]
            check_research_candles(selected_candles)
            result = engine.run(
                strategy,
                config,
                selected_candles,
                backtest_id=backtest_id,
            )
            repository.complete(session, result)
            run = repository.get(session, backtest_id)
            if run is None:
                raise RuntimeError("completed run was not persisted")
            return _run_payload(run)
    except HTTPException:
        raise
    except (ValueError, ArithmeticError) as error:
        if created:
            with request.app.state.session_factory() as session:
                repository.fail(session, backtest_id, str(error))
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        if created:
            with request.app.state.session_factory() as session:
                repository.fail(session, backtest_id, str(error))
        raise
    finally:
        run_slot.release()


@router.get("/{backtest_id}/trades")
def get_backtest_trades(
    backtest_id: str,
    request: Request,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=1000),
    segment: Literal["full", "training", "testing"] | None = None,
) -> dict[str, object]:
    with request.app.state.session_factory() as session:
        run = repository.get(session, backtest_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Backtest not found")
        _require_development_run(run)
        selected = _selected_segment(run, segment)
        orders = repository.list_orders(
            session, backtest_id, offset=offset, limit=limit, segment=selected
        )
        fills = repository.list_fills(
            session, backtest_id, offset=offset, limit=limit, segment=selected
        )
        return {
            "orders": [_order_payload(row) for row in orders],
            "fills": [_fill_payload(row) for row in fills],
            "offset": offset,
            "limit": limit,
            "segment": selected,
        }


@router.get("/{backtest_id}/equity")
def get_backtest_equity(
    backtest_id: str,
    request: Request,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=1000, ge=1, le=5000),
    segment: Literal["full", "training", "testing"] | None = None,
) -> dict[str, object]:
    with request.app.state.session_factory() as session:
        run = repository.get(session, backtest_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Backtest not found")
        _require_development_run(run)
        selected = _selected_segment(run, segment)
        points = repository.list_equity(
            session, backtest_id, offset=offset, limit=limit, segment=selected
        )
        return {
            "equity": [_equity_payload(row) for row in points],
            "offset": offset,
            "limit": limit,
            "segment": selected,
        }


@router.get("/{backtest_id}/candles")
def get_backtest_candles(
    backtest_id: str,
    request: Request,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=1000, ge=1, le=5000),
) -> dict[str, object]:
    with request.app.state.session_factory() as session:
        run = repository.get(session, backtest_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Backtest not found")
        _require_development_run(run)
        rows = repository.list_candles(session, backtest_id, offset=offset, limit=limit)
        try:
            check_research_candles([_candle_data(row) for row in rows])
        except ValueError as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        return {
            "candles": [_candle_payload(row) for row in rows],
            "snapshot_status": run.snapshot_status,
            "offset": offset,
            "limit": limit,
        }


@router.get("/{backtest_id}")
def get_backtest(backtest_id: str, request: Request) -> dict[str, object]:
    with request.app.state.session_factory() as session:
        run = repository.get(session, backtest_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Backtest not found")
        _require_development_run(run)
        return _run_payload(run)
