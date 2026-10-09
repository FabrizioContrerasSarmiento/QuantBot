"""Independent Binance market-data collector process."""

import asyncio
import logging
import random
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.db.session import build_session_factory
from app.logging_config import configure_logging
from app.market_data.providers.base import MarketDataProvider
from app.market_data.providers.binance import BinanceSpotProvider
from app.market_data.repository import CandleRepository, CollectorStatusRepository
from app.market_data.schemas import SUPPORTED_INTERVALS, CandleData, CollectorStatusData

logger = logging.getLogger(__name__)


class DatabaseCollectorLock:
    """PostgreSQL advisory lock preventing duplicate collectors per market."""

    def __init__(self, engine: Engine, key: str) -> None:
        self.engine = engine
        self.key = key
        self.connection = None

    def acquire(self) -> bool:
        if self.engine.dialect.name != "postgresql":
            return True
        self.connection = self.engine.connect()
        acquired = self.connection.execute(
            text("SELECT pg_try_advisory_lock(hashtext(:key))"), {"key": self.key}
        ).scalar_one()
        if not acquired:
            self.connection.close()
            self.connection = None
        return bool(acquired)

    def release(self) -> None:
        if self.connection is not None:
            self.connection.execute(
                text("SELECT pg_advisory_unlock(hashtext(:key))"), {"key": self.key}
            )
            self.connection.close()
            self.connection = None


class MarketCollector:
    """Bootstraps, streams, repairs gaps and persists one public market."""

    def __init__(
        self,
        *,
        provider: MarketDataProvider,
        session_factory: sessionmaker[Session],
        engine: Engine,
        settings: Settings,
    ) -> None:
        self.provider = provider
        self.session_factory = session_factory
        self.engine = engine
        self.settings = settings
        self.candles = CandleRepository()
        self.statuses = CollectorStatusRepository()
        self.stop_event = asyncio.Event()
        self._last_rest_request = 0.0
        self._rate_lock = asyncio.Lock()
        self._lock = DatabaseCollectorLock(
            engine, f"quantbot:collector:{provider.exchange}:{settings.market_symbol.upper()}"
        )
        self._health_path = Path(tempfile.gettempdir()) / "quantbot-collector-health"

    async def run(self) -> None:
        """Run until shutdown, reconnecting on public-stream failures."""

        if not self._lock.acquire():
            logger.error(
                "collector_lock_not_acquired", extra={"market": self.settings.market_symbol}
            )
            return
        try:
            await self.bootstrap()
            await self._stream_forever()
        finally:
            self._set_status("stopped", 0, None)
            self._lock.release()
            self.engine.dispose()

    async def stop(self) -> None:
        """Request clean shutdown after current WebSocket message."""

        self.stop_event.set()

    async def bootstrap(self) -> None:
        """Fetch configurable history for each configured interval."""

        for interval in self.settings.normalized_market_intervals:
            await self._rate_limit()
            candles = await self.provider.fetch_candles(
                self.settings.market_symbol,
                interval,
                limit=self.settings.market_history_limit,
            )
            for candle in candles:
                self._persist(candle)
            self._set_status("bootstrapped", 0, None)
            logger.info(
                "market_history_bootstrapped", extra={"interval": interval, "count": len(candles)}
            )

    async def _stream_forever(self) -> None:
        attempt = 0
        while not self.stop_event.is_set():
            try:
                self._set_status("connecting", attempt, None)
                async for candle in self.provider.stream_candles(
                    self.settings.market_symbol, self.settings.normalized_market_intervals
                ):
                    if self.stop_event.is_set():
                        break
                    await self.handle_candle(candle)
                    attempt = 0
            except Exception as error:  # Public network failures must not kill collector.
                attempt += 1
                message = str(error)[:500]
                self._set_status("reconnecting", attempt, message)
                delay = min(60.0, 1.0 * (2 ** min(attempt, 6))) + random.uniform(0, 0.5)
                logger.warning(
                    "market_stream_reconnecting", extra={"attempt": attempt, "delay": delay}
                )
                try:
                    await asyncio.wait_for(self.stop_event.wait(), timeout=delay)
                except TimeoutError:
                    pass

    async def handle_candle(self, candle: CandleData) -> None:
        """Repair a confirmed gap, then persist current candle idempotently."""

        latest = self._latest_closed(candle.interval)
        if candle.is_closed and latest is not None:
            latest_open_time = (
                latest.open_time.replace(tzinfo=UTC)
                if latest.open_time.tzinfo is None
                else latest.open_time
            )
            expected = latest_open_time + timedelta(
                milliseconds=SUPPORTED_INTERVALS[candle.interval]
            )
            if candle.open_time > expected:
                await self._recover_gap(
                    candle.interval,
                    int(expected.timestamp() * 1000),
                    int(candle.open_time.timestamp() * 1000) - 1,
                )
        self._persist(candle)
        self._set_status("connected", 0, None)

    async def _recover_gap(self, interval: str, start_time_ms: int, end_time_ms: int) -> None:
        """Fetch and idempotently store missing historical candles."""

        cursor = start_time_ms
        while cursor <= end_time_ms:
            await self._rate_limit()
            missing = await self.provider.fetch_candles(
                self.settings.market_symbol,
                interval,
                limit=1000,
                start_time_ms=cursor,
                end_time_ms=end_time_ms,
            )
            if not missing:
                logger.warning(
                    "market_gap_not_filled", extra={"interval": interval, "start": cursor}
                )
                return
            for candle in missing:
                self._persist(candle)
            cursor = int(missing[-1].open_time.timestamp() * 1000) + SUPPORTED_INTERVALS[interval]
            logger.info("market_gap_recovered", extra={"interval": interval, "count": len(missing)})

    async def _rate_limit(self) -> None:
        """Keep public REST requests below a conservative four per second."""

        async with self._rate_lock:
            delay = 0.25 - (asyncio.get_running_loop().time() - self._last_rest_request)
            if delay > 0:
                await asyncio.sleep(delay)
            self._last_rest_request = asyncio.get_running_loop().time()

    def _persist(self, candle: CandleData) -> None:
        with self.session_factory() as session:
            self.candles.upsert(session, candle)

    def _latest_closed(self, interval: str):
        with self.session_factory() as session:
            return self.candles.latest_closed(
                session,
                exchange=self.provider.exchange,
                symbol=self.settings.market_symbol,
                interval=interval,
            )

    def _set_status(self, state: str, attempt: int, error: str | None) -> None:
        now = datetime.now(tz=UTC)
        with self.session_factory() as session:
            for interval in self.settings.normalized_market_intervals:
                self.statuses.upsert(
                    session,
                    CollectorStatusData(
                        exchange=self.provider.exchange,
                        symbol=self.settings.market_symbol.upper(),
                        interval=interval,
                        state=state,
                        reconnect_attempt=attempt,
                        last_message_at=now if state == "connected" else None,
                        last_error=error,
                    ),
                )
        if state in {"bootstrapped", "connected", "reconnecting"}:
            self._health_path.touch()


async def run_collector() -> None:
    """Start default public Binance collector."""

    settings = get_settings()
    configure_logging(settings.log_level)
    if not settings.collector_enabled:
        logger.info("collector_disabled")
        return
    engine, session_factory = build_session_factory(settings)
    collector = MarketCollector(
        provider=BinanceSpotProvider(),
        session_factory=session_factory,
        engine=engine,
        settings=settings,
    )
    await collector.run()


if __name__ == "__main__":
    asyncio.run(run_collector())
