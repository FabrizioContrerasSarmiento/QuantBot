import asyncio
from collections.abc import AsyncIterator

from app.market_data.collector import MarketCollector
from app.market_data.schemas import CandleData
from tests.market_fixtures import candle


class GapProvider:
    exchange = "binance"

    def __init__(self) -> None:
        self.recovery_calls: list[tuple[int | None, int | None]] = []

    async def fetch_candles(self, *args, **kwargs) -> list[CandleData]:
        self.recovery_calls.append((kwargs.get("start_time_ms"), kwargs.get("end_time_ms")))
        return [candle(1)] if kwargs.get("start_time_ms") is not None else []

    async def stream_candles(self, *args, **kwargs) -> AsyncIterator[CandleData]:
        if False:
            yield candle()


def test_collector_recovers_missing_closed_candle(app, test_settings) -> None:
    provider = GapProvider()
    collector = MarketCollector(
        provider=provider,
        session_factory=app.state.session_factory,
        engine=app.state.engine,
        settings=test_settings.model_copy(update={"market_intervals": "1m"}),
    )

    async def run() -> None:
        await collector.handle_candle(candle(0))
        await collector.handle_candle(candle(2))

    asyncio.run(run())
    with app.state.session_factory() as session:
        rows = collector.candles.list_candles(
            session,
            exchange="binance",
            symbol="BTCUSDT",
            interval="1m",
            limit=10,
        )

    assert [row.open_time.minute for row in rows] == [0, 1, 2]
    assert provider.recovery_calls[-1][0] is not None


def test_collector_reconnects_after_stream_error(app, test_settings) -> None:
    class FailingProvider(GapProvider):
        async def stream_candles(self, *args, **kwargs) -> AsyncIterator[CandleData]:
            collector.stop_event.set()
            raise ConnectionError("network down")
            yield candle()

    collector = MarketCollector(
        provider=FailingProvider(),
        session_factory=app.state.session_factory,
        engine=app.state.engine,
        settings=test_settings.model_copy(update={"market_intervals": "1m"}),
    )
    states: list[str] = []
    collector._set_status = lambda state, attempt, error: states.append(state)  # type: ignore[method-assign]

    asyncio.run(collector._stream_forever())

    assert "reconnecting" in states
