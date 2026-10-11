"""FastAPI endpoints for analytical strategy evaluation and signal queries."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import ValidationError

from app.db.models import MarketCandle, StrategySignal
from app.market_data.repository import CandleRepository
from app.market_data.schemas import CandleData
from app.strategies.engine import StrategyEngine
from app.strategies.registry import registry
from app.strategies.repository import SignalRepository
from app.strategies.schemas import EvaluationRequest

router = APIRouter(prefix="/api/strategies", tags=["strategies"])
candle_repository = CandleRepository()
signal_repository = SignalRepository()
engine = StrategyEngine(signal_repository)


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


def _signal_payload(signal: StrategySignal) -> dict[str, object]:
    return {
        "id": signal.id,
        "strategy_id": signal.strategy_id,
        "strategy_name": signal.strategy_name,
        "strategy_config": signal.strategy_config,
        "config_hash": signal.config_hash,
        "exchange": signal.exchange,
        "symbol": signal.symbol,
        "interval": signal.interval,
        "candle_open_time": _utc(signal.candle_open_time).isoformat(),
        "evaluated_at": _utc(signal.evaluated_at).isoformat(),
        "action": signal.action,
        "is_active": signal.is_active,
        "metadata": signal.signal_metadata,
    }


@router.get("")
def list_strategies() -> dict[str, object]:
    """Return all registered strategy definitions."""

    return {"strategies": registry.list()}


@router.get("/signals")
def list_signals(
    request: Request,
    strategy_id: str | None = Query(default=None, max_length=64),
    symbol: str | None = Query(default=None, min_length=3, max_length=32),
    interval: Literal["1m", "5m"] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(default=500, ge=1, le=1000),
    include_inactive: bool = False,
) -> dict[str, object]:
    """Query persisted BUY and SELL analytical events."""

    if start is not None and start.tzinfo is None:
        raise HTTPException(status_code=422, detail="start must include timezone")
    if end is not None and end.tzinfo is None:
        raise HTTPException(status_code=422, detail="end must include timezone")
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must be before end")
    settings = request.app.state.settings
    with request.app.state.session_factory() as session:
        rows = signal_repository.list(
            session,
            exchange=settings.market_exchange,
            strategy_id=strategy_id,
            symbol=symbol,
            interval=interval,
            start=_utc(start) if start else None,
            end=_utc(end) if end else None,
            limit=limit,
            include_inactive=include_inactive,
        )
        payload = [_signal_payload(row) for row in rows]
    return {"signals": payload}


@router.get("/signals/{signal_id}/revisions")
def signal_revisions(signal_id: int, request: Request) -> dict[str, object]:
    with request.app.state.session_factory() as session:
        signal = session.get(StrategySignal, signal_id)
        if signal is None:
            raise HTTPException(status_code=404, detail="Signal not found")
        rows = signal_repository.list_revisions(session, signal_id)
        return {
            "signal_id": signal_id,
            "revisions": [
                {
                    "action": row.action,
                    "metadata": row.signal_metadata,
                    "evaluated_at": _utc(row.evaluated_at).isoformat(),
                    "replaced_at": _utc(row.replaced_at).isoformat(),
                    "reason": row.reason,
                }
                for row in rows
            ],
        }


@router.get("/{strategy_id}")
def get_strategy(strategy_id: str) -> dict[str, object]:
    """Return defaults, validation schema and rules for one strategy."""

    try:
        return registry.describe(strategy_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail="Unknown strategy") from error


@router.post("/evaluate")
def evaluate_strategy(payload: EvaluationRequest, request: Request) -> dict[str, object]:
    """Evaluate bounded closed history and persist only BUY/SELL signals."""

    try:
        strategy = registry.create(payload.strategy_id, payload.parameters)
    except KeyError as error:
        raise HTTPException(status_code=404, detail="Unknown strategy") from error
    except ValidationError as error:
        raise HTTPException(status_code=422, detail=error.errors(include_context=False)) from error
    settings = request.app.state.settings
    with request.app.state.session_factory() as session:
        candle_repository.lock_market(
            session, settings.market_exchange, payload.symbol, payload.interval
        )
        rows = candle_repository.list_candles(
            session,
            exchange=settings.market_exchange,
            symbol=payload.symbol,
            interval=payload.interval,
            limit=payload.limit,
            start=_utc(payload.start) if payload.start else None,
            end=_utc(payload.end) if payload.end else None,
            closed_only=True,
        )
        try:
            candles = [_candle_data(row) for row in rows]

            def verify_dataset() -> None:
                current = candle_repository.list_candles(
                    session,
                    exchange=settings.market_exchange,
                    symbol=payload.symbol,
                    interval=payload.interval,
                    limit=payload.limit,
                    start=_utc(payload.start) if payload.start else None,
                    end=_utc(payload.end) if payload.end else None,
                    closed_only=True,
                )
                if [row.model_dump() for row in candles] != [
                    _candle_data(row).model_dump() for row in current
                ]:
                    raise ValueError("market dataset changed during evaluation")

            result = engine.evaluate(
                strategy, candles, session=session, before_persist=verify_dataset
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
    return result.model_dump(mode="json")
