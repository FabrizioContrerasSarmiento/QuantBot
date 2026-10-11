"""Regression checks for the Phase 4.1 audit findings."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.backtesting.engine import BacktestEngine
from app.backtesting.portfolio import Portfolio
from app.backtesting.repository import code_version
from app.backtesting.schemas import BacktestConfig
from app.db.models import BacktestCandle, BacktestEquityPoint, BacktestFill, BacktestOrder
from app.market_data.repository import CandleRepository
from app.market_data.schemas import CandleData
from app.strategies.registry import registry
from tests.market_fixtures import candle


def backtest_payload(**updates: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "strategy_id": "donchian_breakout",
        "strategy_parameters": {"lookback_period": 1},
        "symbol": "BTCUSDT",
        "interval": "1m",
        "limit": 50,
    }
    payload.update(updates)
    return payload


def seed_prices(app, prices: list[int]) -> list[CandleData]:
    history = [price_candle(index, price) for index, price in enumerate(prices)]
    with app.state.session_factory() as session:
        for item in history:
            CandleRepository().upsert(session, item)
    return history


def price_candle(index: int, price: int) -> CandleData:
    opened = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=index)
    value = Decimal(price)
    return CandleData(
        exchange="binance",
        symbol="BTCUSDT",
        interval="1m",
        open_time=opened,
        close_time=opened + timedelta(minutes=1, milliseconds=-1),
        open=value,
        high=value + 1,
        low=value - 1,
        close=value,
        volume=Decimal(10),
        is_closed=True,
    )


def test_h01_rejects_a_signal_at_000230_before_execution_at_000200() -> None:
    history = [candle(minute=i, close=str(100 + i), high=str(101 + i)) for i in range(4)]
    delayed_close = history[2].open_time + timedelta(seconds=30)
    assert delayed_close.time().isoformat() == "00:02:30"
    assert history[2].open_time.time().isoformat() == "00:02:00"
    with pytest.raises(ValidationError, match="precede the next candle open"):
        CandleData(**{**history[1].model_dump(), "close_time": delayed_close})
    # model_copy(update=...) can bypass Pydantic's validators; the engine checks again.
    history[1] = history[1].model_copy(update={"close_time": delayed_close})
    strategy = registry.create("donchian_breakout", {"lookback_period": 1})
    with pytest.raises(ValueError, match="next candle open"):
        BacktestEngine().run(strategy, BacktestConfig(**backtest_payload()), history)


def test_h01_rejects_confirmed_candle_with_invalid_duration_even_before_signals() -> None:
    history = [candle(minute=i) for i in range(4)]
    history[0] = history[0].model_copy(
        update={"close_time": history[0].open_time + timedelta(minutes=2)}
    )
    strategy = registry.create("donchian_breakout", {"lookback_period": 1})
    with pytest.raises(ValueError, match="next candle open"):
        BacktestEngine().run(strategy, BacktestConfig(**backtest_payload()), history)


def test_h03_conservative_sizing_never_spends_more_than_available() -> None:
    for capital, rate in [("13", ".0478"), ("1000", ".001"), ("10", ".1")]:
        portfolio = Portfolio(Decimal(capital))
        transaction = portfolio.buy(Decimal(100), Decimal(1), Decimal(rate))
        assert transaction.cash_after >= 0
        assert (
            transaction.cash_after
            == Decimal(capital) - transaction.notional - transaction.commission
        )
        assert transaction.notional + transaction.commission <= Decimal(capital)
        assert transaction.commission >= transaction.notional * Decimal(rate)
    history = [candle(minute=i, close="100", high="101") for i in range(4)]
    result = BacktestEngine().run(
        registry.create("donchian_breakout", {"lookback_period": 1}),
        BacktestConfig(**backtest_payload(initial_capital="13", commission_rate=".0478")),
        history,
    )
    assert result.metrics.final_equity <= Decimal(13)


def test_h04_end_inside_candle_excludes_unavailable_close(client, app) -> None:
    history = seed_prices(app, [100, 100, 102, 99, 103, 98])
    end = history[4].open_time + timedelta(seconds=30)
    response = client.post("/api/backtests/run", json=backtest_payload(end=end.isoformat()))
    assert response.status_code == 200, response.text
    run = response.json()
    assert datetime.fromisoformat(run["dataset_end"]) <= end
    assert run["candle_count"] == 4


def test_h05_hash_covers_close_time_and_snapshot_survives_market_revision(client, app) -> None:
    history = seed_prices(app, [100, 100, 102, 99, 103, 98])
    first = client.post("/api/backtests/run", json=backtest_payload()).json()
    assert first["status"] == "completed"
    saved = client.get(f"/api/backtests/{first['backtest_id']}/candles").json()["candles"]
    assert len(saved) == len(history)
    assert saved[2]["close"] == "102.0000000000"
    assert first["strategy_code_version"] != "phase4-v1"

    shifted = [
        item.model_copy(update={"close_time": item.close_time - timedelta(milliseconds=1)})
        for item in history
    ]
    before = BacktestEngine._dataset_hash(history)
    after = BacktestEngine._dataset_hash(shifted)
    assert before != after

    corrected = history[2].model_copy(update={"close": Decimal(104), "high": Decimal(105)})
    with app.state.session_factory() as session:
        CandleRepository().upsert(session, corrected)
    second = client.post("/api/backtests/run", json=backtest_payload()).json()
    assert second["dataset_hash"] != first["dataset_hash"]
    assert client.get(f"/api/backtests/{first['backtest_id']}/candles").json()["candles"] == saved
    assert len(client.get(f"/api/backtests/{second['backtest_id']}/candles").json()["candles"]) == 6


def test_h05_container_version_requires_a_full_commit_hash(monkeypatch) -> None:
    commit = "a" * 40
    monkeypatch.setenv("QUANTBOT_CODE_VERSION", commit)
    assert code_version() == commit
    monkeypatch.setenv("QUANTBOT_CODE_VERSION", "phase4-v1")
    assert code_version() != "phase4-v1"


def test_h06_training_and_testing_artifacts_are_persisted_and_filterable(client, app) -> None:
    seed_prices(app, [100, 100, 102, 99, 103, 98, 104, 100, 105, 99])
    response = client.post("/api/backtests/run", json=backtest_payload(split_mode="70_30"))
    assert response.status_code == 200, response.text
    run = response.json()
    run_id = run["backtest_id"]
    training_trades = client.get(f"/api/backtests/{run_id}/trades?segment=training").json()
    testing_trades = client.get(f"/api/backtests/{run_id}/trades?segment=testing").json()
    training_equity = client.get(f"/api/backtests/{run_id}/equity?segment=training").json()
    testing_equity = client.get(f"/api/backtests/{run_id}/equity?segment=testing").json()
    assert len(training_equity["equity"]) == 7
    assert len(testing_equity["equity"]) == 3
    assert len(training_trades["fills"]) == run["segment_metrics"]["training"]["execution_count"]
    assert len(testing_trades["fills"]) == run["segment_metrics"]["testing"]["execution_count"]
    assert len(training_trades["fills"]) > 0
    assert all(item["segment"] == "training" for item in training_trades["fills"])
    assert all(item["segment"] == "testing" for item in testing_trades["fills"])
    assert client.get(f"/api/backtests/{run_id}/trades").json() == testing_trades
    assert client.get(f"/api/backtests/{run_id}/equity").json() == testing_equity
    assert client.get(f"/api/backtests/{run_id}/trades?segment=full").status_code == 422
    with app.state.session_factory() as session:
        assert len(session.scalars(select(BacktestCandle)).all()) == 10
        assert len(session.scalars(select(BacktestOrder)).all()) == (
            len(training_trades["orders"]) + len(testing_trades["orders"])
        )
        assert len(session.scalars(select(BacktestFill)).all()) == (
            len(training_trades["fills"]) + len(testing_trades["fills"])
        )
        assert len(session.scalars(select(BacktestEquityPoint)).all()) == 10


def test_h07_rejects_quantity_that_postgres_would_store_as_zero() -> None:
    prices = [price_candle(i, 50000) for i in range(4)]
    strategy = registry.create("donchian_breakout", {"lookback_period": 1})
    config = BacktestConfig(**backtest_payload(allocation="1e-18"))
    # Buy & Hold uses 100% and succeeds; an actual BUY signal with tiny allocation must fail.
    prices[1] = prices[1].model_copy(update={"close": Decimal(50002), "high": Decimal(50003)})
    with pytest.raises(ValueError, match="below persisted precision"):
        BacktestEngine().run(strategy, config, prices)


def test_h08_correction_invalidates_signal_and_revisions_remain_queryable(client, app) -> None:
    history = seed_prices(app, [100, 100, 102, 99])
    request = {
        "strategy_id": "donchian_breakout",
        "parameters": {"lookback_period": 1},
        "symbol": "BTCUSDT",
        "interval": "1m",
        "limit": 20,
    }
    initial = client.post("/api/strategies/evaluate", json=request)
    assert initial.status_code == 200, initial.text
    before = client.get("/api/strategies/signals").json()["signals"]
    original = next(
        row for row in before if row["candle_open_time"] == history[2].open_time.isoformat()
    )
    assert original["action"] == "BUY"
    corrected = history[2].model_copy(update={"close": Decimal(98), "low": Decimal(97)})
    with app.state.session_factory() as session:
        CandleRepository().upsert(session, corrected)
    inactive = client.get("/api/strategies/signals?include_inactive=true").json()["signals"]
    assert any(row["id"] == original["id"] and not row["is_active"] for row in inactive)
    assert all(
        row["id"] != original["id"]
        for row in client.get("/api/strategies/signals").json()["signals"]
    )
    evaluated = client.post("/api/strategies/evaluate", json=request)
    assert evaluated.status_code == 200, evaluated.text
    current = next(
        row
        for row in client.get("/api/strategies/signals").json()["signals"]
        if row["id"] == original["id"]
    )
    assert current["action"] == "SELL"
    revisions = client.get(f"/api/strategies/signals/{original['id']}/revisions").json()
    assert revisions["revisions"][-1]["action"] == "BUY"
    assert client.post("/api/strategies/evaluate", json=request).json()["persisted_signals"] == 0


@pytest.mark.parametrize(
    ("strategy_id", "parameters"),
    [
        ("moving_average_crossover", {"ma_type": "SMA"}),
        ("moving_average_crossover", {"ma_type": "EMA"}),
        ("rsi_mean_reversion", {}),
        ("donchian_breakout", {}),
    ],
)
def test_registered_strategies_cannot_change_past_signals_when_future_is_added(
    strategy_id: str, parameters: dict[str, object]
) -> None:
    history = [price_candle(i, 100 + ((i * 17) % 31) - 15) for i in range(80)]
    strategy = registry.create(strategy_id, parameters)
    evaluated_at = history[-1].close_time
    complete = strategy.evaluate(history, evaluated_at)
    for count in range(1, len(history) + 1):
        assert strategy.evaluate(history[:count], evaluated_at) == complete[:count]
