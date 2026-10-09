"""Binance Spot public REST and WebSocket provider."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import websockets

from app.market_data.schemas import SUPPORTED_INTERVALS, CandleData, utc_from_milliseconds


class BinanceSpotProvider:
    """Consumes only Binance public Spot endpoints."""

    exchange = "binance"
    rest_url = "https://api.binance.com/api/v3/klines"
    websocket_url = "wss://stream.binance.com:9443/stream?streams="

    async def fetch_candles(
        self,
        symbol: str,
        interval: str,
        *,
        limit: int = 500,
        start_time_ms: int | None = None,
        end_time_ms: int | None = None,
    ) -> list[CandleData]:
        """Fetch public historical klines with Binance request limits."""

        if interval not in SUPPORTED_INTERVALS:
            raise ValueError(f"Unsupported interval: {interval}")
        params: dict[str, int | str] = {
            "symbol": symbol.upper(),
            "interval": interval,
            "limit": min(max(limit, 1), 1000),
        }
        if start_time_ms is not None:
            params["startTime"] = start_time_ms
        if end_time_ms is not None:
            params["endTime"] = end_time_ms

        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(self.rest_url, params=params)
            response.raise_for_status()
        now = datetime.now(tz=UTC)
        return [self._from_rest_row(row, symbol.upper(), interval, now) for row in response.json()]

    async def stream_candles(
        self, symbol: str, intervals: tuple[str, ...]
    ) -> AsyncIterator[CandleData]:
        """Yield normalized kline updates from Binance combined streams."""

        streams = "/".join(f"{symbol.lower()}@kline_{interval}" for interval in intervals)
        async with websockets.connect(f"{self.websocket_url}{streams}", ping_interval=20) as socket:
            async for raw_message in socket:
                payload = json.loads(raw_message)
                yield self._from_websocket_payload(payload["data"])

    def _from_rest_row(
        self, row: list[object], symbol: str, interval: str, now: datetime
    ) -> CandleData:
        close_time = utc_from_milliseconds(int(row[6]))
        return CandleData(
            exchange=self.exchange,
            symbol=symbol,
            interval=interval,
            open_time=utc_from_milliseconds(int(row[0])),
            close_time=close_time,
            open=Decimal(str(row[1])),
            high=Decimal(str(row[2])),
            low=Decimal(str(row[3])),
            close=Decimal(str(row[4])),
            volume=Decimal(str(row[5])),
            is_closed=close_time < now,
        )

    def _from_websocket_payload(self, payload: dict[str, object]) -> CandleData:
        kline = payload["k"]
        assert isinstance(kline, dict)
        return CandleData(
            exchange=self.exchange,
            symbol=str(kline["s"]),
            interval=str(kline["i"]),
            open_time=utc_from_milliseconds(int(kline["t"])),
            close_time=utc_from_milliseconds(int(kline["T"])),
            open=Decimal(str(kline["o"])),
            high=Decimal(str(kline["h"])),
            low=Decimal(str(kline["l"])),
            close=Decimal(str(kline["c"])),
            volume=Decimal(str(kline["v"])),
            is_closed=bool(kline["x"]),
        )
