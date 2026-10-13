"""FastAPI market-data endpoints and normalized WebSocket feed."""

import asyncio
from datetime import UTC, datetime
from typing import Literal, NamedTuple

from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from sqlalchemy import distinct, select

from app.db.models import MarketCandle
from app.market_data.repository import CandleRepository, CollectorStatusRepository
from app.market_data.schemas import SUPPORTED_INTERVALS
from app.research_policy import (
    HOLDOUT_START,
    LAST_DEVELOPMENT_CLOSE,
    check_research_candles,
    check_research_period,
)

router = APIRouter(prefix="/api/market", tags=["market"])
websocket_router = APIRouter(tags=["market"])
candle_repository = CandleRepository()
status_repository = CollectorStatusRepository()


class _StoredCandleTimes(NamedTuple):
    open_time: datetime
    close_time: datetime


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def candle_payload(candle: MarketCandle) -> dict[str, str | bool | int]:
    """Serialize Decimal and timestamps without precision loss."""

    return {
        "id": candle.id,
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
        "updated_at": _utc(candle.updated_at).isoformat(),
    }


@router.get("/symbols")
def symbols(request: Request) -> dict[str, object]:
    """Return configured market plus any persisted symbols."""

    settings = request.app.state.settings
    with request.app.state.session_factory() as session:
        rows = session.scalars(select(distinct(MarketCandle.symbol))).all()
    values = sorted({settings.market_symbol.upper(), *rows})
    return {
        "exchange": settings.market_exchange,
        "symbols": values,
        "intervals": settings.normalized_market_intervals,
    }


@router.get("/candles")
def candles(
    request: Request,
    symbol: str = Query(default="BTCUSDT", min_length=3, max_length=32),
    interval: Literal["1m", "5m", "1h", "4h"] = "1m",
    limit: int = Query(default=300, ge=1, le=1000),
    start: datetime | None = None,
    end: datetime | None = None,
    purpose: Literal["operational", "research"] = "operational",
) -> dict[str, object]:
    """Return stored candles in chronological order."""

    if start is not None and start.tzinfo is None:
        raise HTTPException(status_code=422, detail="start must include timezone")
    if end is not None and end.tzinfo is None:
        raise HTTPException(status_code=422, detail="end must include timezone")
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must be before end")
    if purpose == "research":
        try:
            check_research_period(start, end)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
    query_end = _utc(end) if end else None
    if purpose == "research":
        query_end = min(query_end, LAST_DEVELOPMENT_CLOSE) if query_end else LAST_DEVELOPMENT_CLOSE
    settings = request.app.state.settings
    with request.app.state.session_factory() as session:
        rows = candle_repository.list_candles(
            session,
            exchange=settings.market_exchange,
            symbol=symbol,
            interval=interval,
            limit=limit,
            start=_utc(start) if start else None,
            end=query_end,
            closed_only=purpose == "research",
        )
        if purpose == "research":
            try:
                check_research_candles(
                    [_StoredCandleTimes(_utc(row.open_time), _utc(row.close_time)) for row in rows]
                )
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
    return {
        "exchange": settings.market_exchange,
        "symbol": symbol.upper(),
        "interval": interval,
        "candles": [candle_payload(row) for row in rows],
    }


@router.get("/status")
def status(
    request: Request, symbol: str | None = Query(default=None, max_length=32)
) -> dict[str, object]:
    """Return collector state persisted by independent collector service."""

    settings = request.app.state.settings
    with request.app.state.session_factory() as session:
        rows = status_repository.list(
            session, exchange=settings.market_exchange, symbol=symbol or settings.market_symbol
        )
    return {
        "exchange": settings.market_exchange,
        "collector_enabled": settings.collector_enabled,
        "streams": [
            {
                "exchange": row.exchange,
                "symbol": row.symbol,
                "interval": row.interval,
                "state": row.state,
                "reconnect_attempt": row.reconnect_attempt,
                "last_message_at": _utc(row.last_message_at).isoformat()
                if row.last_message_at
                else None,
                "last_error": row.last_error,
                "updated_at": _utc(row.updated_at).isoformat(),
            }
            for row in rows
        ],
    }


@websocket_router.websocket("/ws/market")
async def market_websocket(websocket: WebSocket) -> None:
    """Poll persisted updates and push normalized real market candles."""

    application = websocket.scope["app"]
    settings = application.state.settings
    symbol = websocket.query_params.get("symbol", settings.market_symbol).upper()
    interval = websocket.query_params.get("interval", "1m")
    purpose = websocket.query_params.get("purpose", "operational")
    if interval not in SUPPORTED_INTERVALS or purpose not in {"operational", "research"}:
        await websocket.close(code=1008, reason="Unsupported interval")
        return
    await websocket.accept()
    last_update: datetime | None = None
    try:
        while True:
            with application.state.session_factory() as session:
                if purpose == "research":
                    candle = session.scalar(
                        select(MarketCandle)
                        .where(
                            MarketCandle.exchange == settings.market_exchange,
                            MarketCandle.symbol == symbol,
                            MarketCandle.interval == interval,
                            MarketCandle.is_closed.is_(True),
                            MarketCandle.open_time < HOLDOUT_START,
                            MarketCandle.close_time < HOLDOUT_START,
                        )
                        .order_by(MarketCandle.open_time.desc())
                        .limit(1)
                    )
                else:
                    candle = candle_repository.latest_candle(
                        session,
                        exchange=settings.market_exchange,
                        symbol=symbol,
                        interval=interval,
                    )
                streams = status_repository.list(
                    session, exchange=settings.market_exchange, symbol=symbol
                )
                stream = next((item for item in streams if item.interval == interval), None)
                if candle is not None and (
                    last_update is None or _utc(candle.updated_at) > last_update
                ):
                    await websocket.send_json({"type": "candle", "data": candle_payload(candle)})
                    last_update = _utc(candle.updated_at)
                if stream is not None and purpose == "operational":
                    await websocket.send_json(
                        {
                            "type": "status",
                            "data": {
                                "state": stream.state,
                                "reconnect_attempt": stream.reconnect_attempt,
                                "last_message_at": _utc(stream.last_message_at).isoformat()
                                if stream.last_message_at
                                else None,
                                "last_error": stream.last_error,
                            },
                        }
                    )
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        return
