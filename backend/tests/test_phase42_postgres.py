"""Phase 4.2 accounting and concurrent-signal regressions on disposable PostgreSQL."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal, localcontext
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.backtesting.portfolio import Portfolio
from app.config import Settings
from app.db.models import BacktestEquityPoint, BacktestFill, BacktestRun, MarketCandle
from app.main import create_app
from app.market_data.repository import CandleRepository
from app.market_data.schemas import CandleData
from app.strategies.registry import registry

Q = Decimal("1e-18")


@pytest.fixture
def pg():
    url = os.getenv("QUANTBOT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("set QUANTBOT_TEST_DATABASE_URL to a migrated disposable PostgreSQL database")
    app = create_app(Settings(database_url=url, log_level="ERROR"))
    with TestClient(app) as client:
        yield client, app
    app.state.engine.dispose()


def candle(symbol: str, index: int, price: Decimal) -> CandleData:
    opened = datetime(2026, 10, 11, tzinfo=UTC) + timedelta(minutes=index)
    return CandleData(
        exchange="binance",
        symbol=symbol,
        interval="1m",
        open_time=opened,
        close_time=opened + timedelta(minutes=1, milliseconds=-1),
        open=price,
        high=price,
        low=price,
        close=price,
        volume=Decimal(10),
        is_closed=True,
    )


def seed(app, symbol: str, prices: list[Decimal]) -> list[CandleData]:
    items = [candle(symbol, index, price) for index, price in enumerate(prices)]
    with app.state.session_factory() as session:
        for item in items:
            CandleRepository().upsert(session, item)
    return items


def run_payload(symbol: str, **values: str) -> dict[str, object]:
    result: dict[str, object] = {
        "strategy_id": "donchian_breakout",
        "strategy_parameters": {"lookback_period": 1},
        "symbol": symbol,
        "interval": "1m",
        "limit": 20,
        "initial_capital": "1000",
        "commission_rate": "0",
        "spread_bps": "0",
        "slippage_bps": "0",
    }
    result.update(values)
    return result


def assert_persisted_ledger(app, run_id: str) -> list[BacktestFill]:
    with app.state.session_factory() as session, localcontext() as context:
        context.prec = 80
        fills = list(
            session.scalars(select(BacktestFill).where(BacktestFill.backtest_id == run_id))
        )
        points = list(
            session.scalars(
                select(BacktestEquityPoint)
                .where(BacktestEquityPoint.backtest_id == run_id)
                .order_by(BacktestEquityPoint.time)
            )
        )
        assert points
        for fill in fills:
            for field in (
                "reference_price",
                "execution_price",
                "quantity",
                "notional",
                "commission",
                "estimated_execution_cost",
                "cash_before",
                "cash_after",
                "position_before",
                "position_after",
            ):
                value = getattr(fill, field)
                assert value == value.quantize(Q), field
            assert fill.notional == (fill.quantity * fill.execution_price).quantize(
                Q, rounding=ROUND_DOWN
            )
            if fill.action == "BUY":
                assert fill.cash_after == fill.cash_before - fill.notional - fill.commission
                assert fill.position_after == fill.position_before + fill.quantity
            else:
                assert fill.cash_after == fill.cash_before + fill.notional - fill.commission
                assert fill.position_after == fill.position_before - fill.quantity
        for point in points:
            mark = (point.asset_quantity * point.close_price).quantize(Q, rounding=ROUND_DOWN)
            assert point.equity == point.cash + mark
            assert point.cash >= 0 and point.asset_quantity >= 0
        return fills


def test_h07_fractional_quantity_and_successive_small_fills(pg) -> None:
    client, app = pg
    symbol = "P42Q" + uuid4().hex[:12].upper()
    price = Decimal("500000000000000000")
    seed(
        app, symbol, [price, price + 1, price, price - 1, price, price + 1, price, price - 1, price]
    )
    response = client.post("/api/backtests/run", json=run_payload(symbol, allocation="0.00075"))
    assert response.status_code == 200, response.text
    run = response.json()
    fills = assert_persisted_ledger(app, run["backtest_id"])
    buys = [fill for fill in fills if fill.action == "BUY"]
    assert buys and buys[0].quantity == Q
    assert buys[0].notional == Decimal("0.5")
    assert buys[0].cash_after == Decimal("999.5")
    with app.state.session_factory() as session:
        point = session.scalar(select(BacktestEquityPoint).where(
            BacktestEquityPoint.backtest_id == run["backtest_id"],
            BacktestEquityPoint.asset_quantity == Q,
        ).order_by(BacktestEquityPoint.time))
        assert point is not None and point.equity == Decimal(1000)
    assert len(fills) >= 4 and len(buys) >= 2
    assert run["snapshot_status"] == "available"
    assert "gross_return_for_net_accepted_orders" in run["metrics"]
    assert "gross_return_before_costs" not in run["metrics"]


def test_h07_sell_below_money_quantum_is_rejected_without_partial_artifacts(pg) -> None:
    client, app = pg
    symbol = "P42S" + uuid4().hex[:12].upper()
    high = Decimal("500000000000000000")
    seed(app, symbol, [high, high + 1, high, Decimal("1e-10"), Decimal("1e-10")])
    response = client.post("/api/backtests/run", json=run_payload(symbol, allocation="0.001"))
    assert response.status_code == 422, response.text
    assert "SELL notional is below persisted precision" in response.json()["detail"]
    with app.state.session_factory() as session:
        run = session.scalar(select(BacktestRun).where(BacktestRun.symbol == symbol))
        assert run is not None and run.status == "error"
        assert not session.scalars(
            select(BacktestFill).where(BacktestFill.backtest_id == run.id)
        ).all()


def test_h07_minimum_nominal_and_commission_are_persisted_exactly(pg) -> None:
    client, app = pg
    symbol = "P42F" + uuid4().hex[:12].upper()
    seed(app, symbol, [Decimal(1), Decimal(2), Decimal(1), Decimal(1)])
    response = client.post(
        "/api/backtests/run",
        json=run_payload(symbol, allocation="2e-21", commission_rate="0.1"),
    )
    assert response.status_code == 200, response.text
    fills = assert_persisted_ledger(app, response.json()["backtest_id"])
    buy = next(fill for fill in fills if fill.action == "BUY")
    assert (buy.quantity, buy.notional, buy.commission) == (Q, Q, Q)


def test_h07_sell_subquantum_direct_portfolio_rejects_before_mutation() -> None:
    portfolio = Portfolio(Decimal(1000))
    portfolio.buy(Decimal("5e17"), Decimal("0.001"), Decimal(0))
    before = (portfolio.cash, portfolio.position.quantity)
    with pytest.raises(ValueError, match="SELL notional is below persisted precision"):
        portfolio.sell(Decimal("1e-10"), Decimal(0))
    assert (portfolio.cash, portfolio.position.quantity) == before


def test_h07_split_and_buy_hold_reconcile_from_persisted_points(pg) -> None:
    client, app = pg
    symbol = "P42T" + uuid4().hex[:12].upper()
    prices = list(map(Decimal, [100, 100, 102, 99, 103, 98, 104, 100, 105, 99]))
    source = seed(app, symbol, prices)
    response = client.post("/api/backtests/run", json=run_payload(symbol, split_mode="70_30"))
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["dataset_full_start"] == source[0].open_time.isoformat()
    assert run["testing_start"] == source[7].open_time.isoformat()
    assert run["snapshot_status"] == "available"
    fills = assert_persisted_ledger(app, run["backtest_id"])
    assert {fill.segment for fill in fills} == {"training", "testing"}
    with app.state.session_factory() as session:
        points = list(
            session.scalars(
                select(BacktestEquityPoint).where(
                    BacktestEquityPoint.backtest_id == run["backtest_id"]
                )
            )
        )
        assert {point.segment for point in points} == {"training", "testing"}
        # Buy & Hold uses the same ledger settlement policy as the strategy.
        for segment in ("training", "testing"):
            hold = Portfolio(Decimal(1000))
            hold.buy(source[0 if segment == "training" else 7].open, Decimal(1), Decimal(0))
            assert all(
                point.buy_hold_equity == hold.equity(point.close_price)
                for point in points
                if point.segment == segment
            )


def test_h08_correction_waits_for_evaluation_and_retracts_old_signal(pg, monkeypatch) -> None:
    client, app = pg
    symbol = "P42R" + uuid4().hex[:12].upper()
    source = seed(app, symbol, list(map(Decimal, [100, 100, 102, 99])))
    payload = {
        "strategy_id": "donchian_breakout",
        "parameters": {"lookback_period": 1},
        "symbol": symbol,
        "interval": "1m",
        "limit": 4,
    }
    assert client.post("/api/strategies/evaluate", json=payload).status_code == 200
    strategy_type = type(registry.create("donchian_breakout", {"lookback_period": 1}))
    original = strategy_type.evaluate
    calculated, release, writer_started, writer_acquired, writer_done = (
        Event(),
        Event(),
        Event(),
        Event(),
        Event(),
    )

    def delayed(self, candles, evaluated_at):
        signals = original(self, candles, evaluated_at)
        if candles and candles[0].symbol == symbol:
            calculated.set()
            assert release.wait(10)
        return signals

    monkeypatch.setattr(strategy_type, "evaluate", delayed)
    correction = source[2].model_copy(update={"close": Decimal(98), "low": Decimal(97)})

    def correct():
        with app.state.session_factory() as session:
            writer_started.set()
            CandleRepository.lock_market(
                session, correction.exchange, correction.symbol, correction.interval
            )
            writer_acquired.set()
            CandleRepository().upsert(session, correction)
        writer_done.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        evaluation = pool.submit(client.post, "/api/strategies/evaluate", json=payload)
        assert calculated.wait(10)
        writer = pool.submit(correct)
        assert writer_started.wait(10)
        assert not writer_acquired.wait(0.2)  # correction is blocked until publication commits
        release.set()
        assert evaluation.result(timeout=10).status_code == 200
        writer.result(timeout=10)
    assert writer_done.is_set()
    monkeypatch.setattr(strategy_type, "evaluate", original)
    active = client.get(f"/api/strategies/signals?symbol={symbol}").json()["signals"]
    assert all(row["candle_open_time"] != source[2].open_time.isoformat() for row in active)
    assert client.post("/api/strategies/evaluate", json=payload).status_code == 200
    active = client.get(f"/api/strategies/signals?symbol={symbol}").json()["signals"]
    current = next(
        row for row in active if row["candle_open_time"] == source[2].open_time.isoformat()
    )
    assert current["action"] == "SELL"
    revisions = client.get(f"/api/strategies/signals/{current['id']}/revisions").json()
    assert any(row["reason"] == "candle_correction" for row in revisions["revisions"])
    hold_correction = source[2].model_copy(update={"close": Decimal(100), "low": Decimal(100)})
    with app.state.session_factory() as session:
        CandleRepository().upsert(session, hold_correction)
    assert client.post("/api/strategies/evaluate", json=payload).status_code == 200
    active_after_hold = client.get(f"/api/strategies/signals?symbol={symbol}").json()["signals"]
    assert all(row["id"] != current["id"] for row in active_after_hold)
    revisions_after_hold = client.get(
        f"/api/strategies/signals/{current['id']}/revisions"
    ).json()["revisions"]
    assert any(row["action"] == "SELL" and row["reason"] == "candle_correction"
               for row in revisions_after_hold)


def test_h08_simultaneous_evaluations_and_corrections_are_idempotent(pg) -> None:
    client, app = pg
    symbol = "P42C" + uuid4().hex[:12].upper()
    source = seed(app, symbol, list(map(Decimal, [100, 100, 102, 99])))
    payload = {
        "strategy_id": "donchian_breakout",
        "parameters": {"lookback_period": 1},
        "symbol": symbol,
        "interval": "1m",
        "limit": 4,
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda _: client.post("/api/strategies/evaluate", json=payload), range(2))
        )
    assert all(response.status_code == 200 for response in results)
    first = client.get(f"/api/strategies/signals?symbol={symbol}").json()["signals"]
    assert len({(row["candle_open_time"], row["action"]) for row in first}) == len(first)
    assert client.post("/api/strategies/evaluate", json=payload).json()["persisted_signals"] == 0

    corrections = [
        source[2].model_copy(update={"close": Decimal(value), "low": Decimal(value - 1)})
        for value in (98, 97)
    ]

    def write(item: CandleData) -> None:
        with app.state.session_factory() as session:
            CandleRepository().upsert(session, item)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(write, corrections))
    with app.state.session_factory() as session:
        final = session.scalar(
            select(MarketCandle).where(
                MarketCandle.symbol == symbol, MarketCandle.open_time == source[2].open_time
            )
        )
        assert final is not None and final.close in (Decimal(97), Decimal(98))
    assert client.post("/api/strategies/evaluate", json=payload).status_code == 200
    active = client.get(f"/api/strategies/signals?symbol={symbol}").json()["signals"]
    assert (
        next(row for row in active if row["candle_open_time"] == source[2].open_time.isoformat())[
            "action"
        ]
        == "SELL"
    )
