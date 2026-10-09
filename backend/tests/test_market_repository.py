from decimal import Decimal

from app.market_data.repository import CandleRepository
from tests.market_fixtures import candle


def test_duplicate_upsert_is_idempotent_and_final_wins(app) -> None:
    repository = CandleRepository()
    with app.state.session_factory() as session:
        repository.upsert(session, candle(closed=False, close="101.0000000000"))
        repository.upsert(session, candle(closed=True, close="102.0000000000"))
        repository.upsert(session, candle(closed=False, close="101.5000000000"))
        rows = repository.list_candles(
            session,
            exchange="binance",
            symbol="BTCUSDT",
            interval="1m",
            limit=10,
        )

    assert len(rows) == 1
    assert rows[0].is_closed is True
    assert rows[0].close == Decimal("102.0000000000")
