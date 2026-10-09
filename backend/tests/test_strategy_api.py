from sqlalchemy import func, select

from app.db.models import StrategySignal
from app.market_data.repository import CandleRepository
from tests.market_fixtures import candle


def seed_breakout_history(app) -> None:
    repository = CandleRepository()
    with app.state.session_factory() as session:
        repository.upsert(
            session, candle(minute=0, close="100.0000000000", high="101.0000000000")
        )
        repository.upsert(
            session, candle(minute=1, close="101.0000000000", high="102.0000000000")
        )
        repository.upsert(
            session, candle(minute=2, close="103.0000000000", high="104.0000000000")
        )
        repository.upsert(
            session,
            candle(
                minute=3,
                closed=False,
                close="105.0000000000",
                high="106.0000000000",
            ),
        )


def test_strategy_catalog_and_detail(client) -> None:
    catalog = client.get("/api/strategies")
    detail = client.get("/api/strategies/moving_average_crossover")

    assert catalog.status_code == 200
    assert len(catalog.json()["strategies"]) == 3
    assert detail.status_code == 200
    assert detail.json()["defaults"]["fast_period"] == 9
    assert client.get("/api/strategies/unknown").status_code == 404


def test_evaluation_ignores_open_candle_and_persists_idempotently(client, app) -> None:
    seed_breakout_history(app)
    request = {
        "strategy_id": "donchian_breakout",
        "symbol": "BTCUSDT",
        "interval": "1m",
        "parameters": {"lookback_period": 2},
        "limit": 20,
    }

    first = client.post("/api/strategies/evaluate", json=request)
    second = client.post("/api/strategies/evaluate", json=request)
    persisted = client.get(
        "/api/strategies/signals?strategy_id=donchian_breakout&symbol=BTCUSDT&interval=1m"
    )
    with app.state.session_factory() as session:
        count = session.scalar(select(func.count()).select_from(StrategySignal))

    assert first.status_code == 200
    assert first.json()["evaluated_candles"] == 3
    assert first.json()["signals"][0]["action"] == "BUY"
    assert first.json()["persisted_signals"] == 1
    assert second.json()["persisted_signals"] == 0
    assert count == 1
    assert len(persisted.json()["signals"]) == 1


def test_evaluation_returns_hold_for_insufficient_history(client, app) -> None:
    with app.state.session_factory() as session:
        CandleRepository().upsert(session, candle())

    response = client.post(
        "/api/strategies/evaluate",
        json={"strategy_id": "donchian_breakout", "parameters": {"lookback_period": 20}},
    )

    assert response.status_code == 200
    assert response.json()["signals"] == []
    assert response.json()["latest_signal"]["action"] == "HOLD"


def test_evaluation_rejects_invalid_parameters(client) -> None:
    response = client.post(
        "/api/strategies/evaluate",
        json={
            "strategy_id": "moving_average_crossover",
            "parameters": {"fast_period": 21, "slow_period": 9},
        },
    )

    assert response.status_code == 422
