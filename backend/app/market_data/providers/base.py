"""Exchange provider contract."""

from collections.abc import AsyncIterator
from typing import Protocol

from app.market_data.schemas import CandleData


class MarketDataProvider(Protocol):
    """Public exchange adapter used by collector."""

    exchange: str

    async def fetch_candles(
        self,
        symbol: str,
        interval: str,
        *,
        limit: int = 500,
        start_time_ms: int | None = None,
        end_time_ms: int | None = None,
    ) -> list[CandleData]: ...

    async def stream_candles(
        self, symbol: str, intervals: tuple[str, ...]
    ) -> AsyncIterator[CandleData]: ...
