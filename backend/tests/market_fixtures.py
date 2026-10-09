from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.market_data.schemas import CandleData


def candle(
    minute: int = 0,
    *,
    interval: str = "1m",
    closed: bool = True,
    close: str = "101.1234567890",
    high: str = "102.1234567890",
    low: str = "99.1234567890",
) -> CandleData:
    open_time = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=minute)
    return CandleData(
        exchange="binance",
        symbol="BTCUSDT",
        interval=interval,
        open_time=open_time,
        close_time=open_time + timedelta(minutes=1) - timedelta(milliseconds=1),
        open=Decimal("100.1234567890"),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        volume=Decimal("12.1234567890"),
        is_closed=closed,
    )
