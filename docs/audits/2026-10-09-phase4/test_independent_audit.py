"""Read-only audit: all writes are in memory or connection-local pg_temp tables."""

import json
import math
import os
import random
import tempfile
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal as D
from decimal import localcontext
from fractions import Fraction as F
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.backtesting.engine import BacktestEngine
from app.backtesting.metrics import PerformanceAnalyzer
from app.backtesting.portfolio import Portfolio
from app.backtesting.repository import BacktestRepository
from app.backtesting.schemas import BacktestConfig, OrderStatus
from app.config import Settings
from app.db.base import Base
from app.db.models import BacktestEquityPoint, BacktestFill, BacktestOrder
from app.main import create_app
from app.market_data.repository import CandleRepository
from app.market_data.schemas import CandleData
from app.strategies.base import Strategy
from app.strategies.engine import StrategyEngine
from app.strategies.indicators import atr, ema, rsi, sma
from app.strategies.registry import registry
from app.strategies.schemas import SignalAction as A
from app.strategies.schemas import StrategyConfig

EVIDENCE = {}
ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="session", autouse=True)
def evidence_file():
    yield
    output = os.environ.get("QUANTBOT_AUDIT_OUTPUT_DIR")
    directory = Path(output) if output else Path(tempfile.mkdtemp(prefix="quantbot-audit-"))
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "evidence.json").write_text(json.dumps(EVIDENCE, default=str, indent=2))


class Scripted(Strategy):
    strategy_id = "audit_scripted"
    name = "Audit only"
    description = "Temporary deterministic actions"
    rules = "Index actions"
    config_type = StrategyConfig
    minimum_history = 1

    def __init__(self, actions):
        super().__init__(StrategyConfig())
        self.actions = actions

    def evaluate(self, candles, evaluated_at):
        return [
            self.signal(c, evaluated_at, self.actions.get(i, A.HOLD), {})
            for i, c in enumerate(candles)
        ]


def candles(prices, *, closes=None):
    result = []
    for i, price in enumerate(prices):
        p = D(str(price))
        close = D(str(closes[i])) if closes is not None else p
        t = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=i)
        result.append(
            CandleData(
                exchange="binance",
                symbol="BTCUSDT",
                interval="1m",
                open_time=t,
                close_time=t + timedelta(seconds=59, milliseconds=999),
                open=p,
                high=max(p, close),
                low=min(p, close),
                close=close,
                volume=D(10),
                is_closed=True,
            )
        )
    return result


def cfg(**updates):
    values = dict(
        strategy_id="audit_scripted",
        initial_capital="1000",
        allocation="0.95",
        commission_rate="0.001",
        spread_bps="2",
        slippage_bps="5",
        minimum_capital="10",
    )
    values.update(updates)
    return BacktestConfig(**values)


def simulate(data, actions, **updates):
    return BacktestEngine().run(Scripted(actions), cfg(**updates), data, backtest_id="audit")


def rational_decimal(value):
    with localcontext() as ctx:
        ctx.prec = 70
        return D(value.numerator) / D(value.denominator)


def close(actual, expected, tol=D("1e-20")):
    assert abs(actual - expected) <= tol, (str(actual), str(expected))


@pytest.fixture
def memory_app():
    app = create_app(Settings(database_url="sqlite+pysqlite:///:memory:", log_level="ERROR"))
    Base.metadata.create_all(app.state.engine)
    yield app
    app.state.engine.dispose()


def seed(app, data):
    with app.state.session_factory() as session:
        for c in data:
            CandleRepository().upsert(session, c)


def payload(**updates):
    return cfg(
        strategy_id="donchian_breakout", strategy_parameters={"lookback_period": 1}, **updates
    ).model_dump(mode="json")


def test_independent_round_trip_accounting():
    result = simulate(candles([100, 100, 110, 110]), {0: A.BUY, 1: A.SELL})
    buy, sell = result.fills
    budget = F(950)
    rate = F(1, 1000)
    adverse = F(6, 10000)
    buy_price = F(100) * (1 + adverse)
    sell_price = F(110) * (1 - adverse)
    quantity = budget / ((1 + rate) * buy_price)
    buy_notional = quantity * buy_price
    buy_fee = buy_notional * rate
    sell_notional = quantity * sell_price
    sell_fee = sell_notional * rate
    final = F(50) + sell_notional - sell_fee
    realized = sell_notional - sell_fee - budget
    costs = (buy_price - 100) * quantity + (110 - sell_price) * quantity
    close(buy.quantity, rational_decimal(quantity))
    close(buy.commission, rational_decimal(buy_fee))
    close(sell.commission, rational_decimal(sell_fee))
    close(sell.realized_pnl, rational_decimal(realized))
    close(result.metrics.final_equity, rational_decimal(final))
    close(result.metrics.estimated_spread_slippage_costs, rational_decimal(costs))
    assert buy.cash_after == 50 and sell.position_after == 0
    EVIDENCE["manual_round_trip"] = {
        "buy_price": buy.execution_price,
        "quantity": buy.quantity,
        "buy_notional": buy.notional,
        "buy_fee": buy.commission,
        "sell_price": sell.execution_price,
        "sell_notional": sell.notional,
        "sell_fee": sell.commission,
        "realized": sell.realized_pnl,
        "final": result.metrics.final_equity,
        "total_fee": result.metrics.total_commissions,
        "execution_cost": costs,
        "gross_return": result.metrics.gross_return_before_costs,
        "net_return": result.metrics.net_return,
    }


def test_200_independent_portfolio_paths():
    rng = random.Random(431)
    for _ in range(200):
        capital = D(rng.randint(10, 100000))
        allocation = D(rng.randint(1, 99)) / 100
        fee = D(rng.randint(0, 100)) / 1000
        p = D(rng.randint(1, 100000)) / 100
        exit_price = D(rng.randint(1, 100000)) / 100
        portfolio = Portfolio(capital)
        buy = portfolio.buy(p, allocation, fee)
        q = F(capital) * F(allocation) / ((1 + F(fee)) * F(p))
        sale = portfolio.sell(exit_price, fee)
        expected = F(capital) * (1 - F(allocation)) + q * F(exit_price) * (1 - F(fee))
        close(portfolio.cash, rational_decimal(expected), D("1e-17"))
        close(portfolio.cash, capital + sale.realized_pnl, D("1e-17"))
        assert buy.cash_after >= 0 and portfolio.position.quantity == 0


@pytest.mark.parametrize(
    "name,params",
    [
        ("moving_average_crossover", {"ma_type": "SMA"}),
        ("moving_average_crossover", {"ma_type": "EMA"}),
        ("rsi_mean_reversion", {}),
        ("donchian_breakout", {}),
    ],
)
def test_all_strategy_prefixes_are_causal(name, params):
    rng = random.Random(101)
    data = candles([100 + rng.randrange(-15, 16) for _ in range(80)])
    strategy = registry.create(name, params)
    end = data[-1].close_time
    full = strategy.evaluate(data, end)
    for n in range(1, len(data) + 1):
        incremental = strategy.evaluate(data[:n], end)
        assert incremental == full[:n]


@pytest.mark.parametrize(
    "prices",
    [([100] * 60), list(range(100, 160)), list(range(160, 100, -1))],
    ids=["constant", "rising", "falling"],
)
def test_builtin_trend_series(prices):
    data = candles(prices)
    for name, params in [
        ("moving_average_crossover", {"ma_type": "EMA"}),
        ("rsi_mean_reversion", {}),
        ("donchian_breakout", {}),
    ]:
        strategy = registry.create(name, params)
        config = cfg(strategy_id=name, strategy_parameters=params)
        result = BacktestEngine().run(strategy, config, data)
        for fill in result.fills:
            assert fill.execution_time > fill.signal_time
            assert fill.cash_after >= 0 and fill.position_after >= 0
        if prices == [100] * 60:
            assert not result.fills and result.metrics.net_return == 0
        if name == "donchian_breakout" and prices[0] < prices[-1]:
            assert len(result.fills) == 1 and result.fills[0].action == A.BUY


def test_indicators_independent_small_example():
    values = list(map(D, [1, 2, 3, 2, 4]))
    assert sma(values, 3) == [None, None, D(2), D(7) / 3, D(3)]
    assert ema(values, 3) == [None, None, D(2), D(2), D(3)]
    vals = rsi(values, 2)
    assert vals[:4] == [None, None, D(100), D(50)]
    close(vals[-1], rational_decimal(F(250, 3)))
    assert atr(list(map(D, [2, 3, 4])), list(map(D, [0, 1, 2])), list(map(D, [1, 2, 3])), 2) == [
        None,
        D(2),
        D(2),
    ]


def test_t_plus_one_uses_open_and_no_later_close_for_sizing():
    data = candles([100, 200, 300, 400], closes=[150, 1, 900, 500])
    result = simulate(data, {0: A.BUY, 1: A.SELL})
    assert result.fills[0].reference_price == 200
    assert result.fills[1].reference_price == 300
    changed = candles([100, 200, 300, 400], closes=[150, 800, 200, 500])
    assert simulate(changed, {0: A.BUY, 1: A.SELL}).fills == result.fills


def test_unordered_input_and_duplicate_detection():
    data = candles([100, 101, 102, 103])
    assert simulate(data, {0: A.BUY}) == simulate(list(reversed(data)), {0: A.BUY})
    with pytest.raises(ValueError, match="duplicate"):
        simulate(data + [data[1]], {0: A.BUY})


def test_open_candle_filtered_and_gap_aborted():
    data = candles([100] * 5)
    opened = CandleData(**{**data[-1].model_dump(), "is_closed": False})
    assert simulate(data[:-1] + [opened], {0: A.BUY}) == simulate(data[:-1], {0: A.BUY})
    with pytest.raises(ValueError, match="gap"):
        simulate([data[0], data[2], data[3]], {0: A.BUY})


def test_insufficient_history_and_no_closed_candles():
    with pytest.raises(ValueError, match="insufficient"):
        simulate(candles([100]), {})
    with pytest.raises(ValueError, match="no closed"):
        simulate([], {})


def test_duplicate_signals_and_sell_without_position():
    result = simulate(
        candles([100] * 7), {0: A.SELL, 1: A.BUY, 2: A.BUY, 3: A.SELL, 4: A.SELL, 6: A.BUY}
    )
    assert len(result.fills) == 2
    assert [o.reason for o in result.orders] == [
        "no_asset_available",
        "filled_at_next_candle_open",
        "position_already_open",
        "filled_at_next_candle_open",
        "no_asset_available",
        "no_next_continuous_candle",
    ]


def test_buy_without_sufficient_cash_rejected():
    result = simulate(
        candles([100, 100, 1, 1, 1]),
        {0: A.BUY, 1: A.SELL, 2: A.BUY},
        initial_capital="10",
        allocation="1",
        commission_rate="0",
        spread_bps="0",
        slippage_bps="0",
    )
    assert result.orders[-1].reason == "cash_below_minimum_capital"
    assert result.metrics.final_equity == D(".1")


def test_open_position_unrealized_pnl_and_last_signal():
    result = simulate(candles([100, 100, 110, 120]), {0: A.BUY, 3: A.SELL})
    buy = result.fills[0]
    unrealized = buy.quantity * 120 - (buy.notional + buy.commission)
    close(result.metrics.final_equity, D(1000) + unrealized)
    assert result.metrics.closed_trade_count == 0 and result.metrics.win_rate is None
    assert (
        result.metrics.open_position
        and result.orders[-1].status == OrderStatus.UNFILLED_NO_NEXT_CANDLE
    )


def test_extreme_allowed_commission_and_capital_boundary():
    result = simulate(
        candles([100] * 4),
        {0: A.BUY, 1: A.SELL},
        initial_capital="10",
        allocation="1",
        commission_rate=".1",
        spread_bps="1000",
        slippage_bps="1000",
    )
    expected = F(10) * F(85, 115) * F(9, 11)
    close(result.metrics.final_equity, rational_decimal(expected))
    with pytest.raises(ValueError):
        cfg(initial_capital="9.99")


def test_near_zero_price():
    result = simulate(candles(["0.0000000001"] * 4), {0: A.BUY, 1: A.SELL})
    assert result.fills[0].quantity > 10**12
    assert D(990) < result.metrics.final_equity < 1000


def test_metrics_independent_16_losing_roundtrips():
    actions = {i: (A.BUY if i % 2 == 0 else A.SELL) for i in range(32)}
    result = simulate(candles([100] * 34), actions)
    m = result.metrics
    assert m.execution_count == 32 and m.closed_trade_count == 16 and m.win_rate == 0
    assert all(f.realized_pnl < 0 for f in result.fills if f.action == A.SELL)
    assert m.profit_factor == 0 and m.average_gain is None
    close(m.average_loss, sum(f.realized_pnl for f in result.fills if f.action == A.SELL) / 16)
    EVIDENCE["16_losses"] = {
        "net_return": m.net_return,
        "win_rate": m.win_rate,
        "closed": m.closed_trade_count,
    }


def test_metrics_mixed_pnl_and_sharpe_independent():
    result = simulate(
        candles([100, 100, 110, 100, 90, 100, 100]),
        {0: A.BUY, 1: A.SELL, 2: A.BUY, 3: A.SELL, 4: A.BUY, 5: A.SELL},
        commission_rate="0",
        spread_bps="0",
        slippage_bps="0",
    )
    pnl = [f.realized_pnl for f in result.fills if f.action == A.SELL]
    m = result.metrics
    assert m.win_rate == D(1) / 3 and m.closed_trade_count == 3
    close(m.profit_factor, sum(x for x in pnl if x > 0) / abs(sum(x for x in pnl if x < 0)))
    vals = [float(p.equity) for p in result.equity]
    rr = [y / x - 1 for x, y in zip(vals, vals[1:])]
    avg = sum(rr) / len(rr)
    var = sum((r - avg) ** 2 for r in rr) / (len(rr) - 1)
    assert math.isclose(
        float(m.sharpe_ratio), avg / math.sqrt(var) * math.sqrt(525600), rel_tol=1e-12
    )
    expected_dd = max(1 - x / max(vals[: i + 1]) for i, x in enumerate(vals))
    assert math.isclose(float(m.max_drawdown), expected_dd, abs_tol=1e-12)
    assert m.exposure == D(sum(p.asset_quantity > 0 for p in result.equity)) / len(result.equity)


def test_no_trade_and_zero_variance_metrics():
    m = simulate(candles([100] * 5), {}).metrics
    assert m.sharpe_ratio is None and m.win_rate is None and m.profit_factor is None
    assert m.exposure == 0 and m.max_drawdown == 0
    assert PerformanceAnalyzer._sharpe([D(".01")] * 5, "1m") is None


def test_buy_hold_independent():
    result = simulate(candles([100, 110, 120]), {})
    expected = F(120) / F("100.06") / F("1.001") - 1
    close(result.metrics.buy_hold_return, rational_decimal(expected))


def test_split_reset_boundary_and_training_not_changed_by_future():
    data = candles([100] * 7 + [200, 210, 220])
    actions = {4: A.BUY, 6: A.SELL, 7: A.SELL, 8: A.BUY}
    split = simulate(data, actions, split_mode="70_30")
    full = simulate(data, actions)
    assert split.metrics.initial_capital == 1000 and split.equity[0].cash == 1000
    assert len(split.equity) == 3
    assert all(f.signal_time >= data[7].open_time for f in split.fills)
    assert split.orders[0].reason == "no_asset_available"
    changed = simulate(candles([100] * 7 + [1000, 1000, 1000]), actions, split_mode="70_30")
    assert split.segment_metrics["training"] == changed.segment_metrics["training"]
    assert full.metrics.net_return != split.metrics.net_return
    EVIDENCE["split"] = {
        "candle_count": split.candle_count,
        "equity_count": len(split.equity),
        "training_executions": split.segment_metrics["training"].execution_count,
        "persistable_fills": len(split.fills),
        "full_return": full.metrics.net_return,
        "test_return": split.metrics.net_return,
    }


def test_repeatability_fixed_id_and_economic_identity():
    data = candles([100, 101, 102, 103])
    first = simulate(data, {0: A.BUY, 2: A.SELL})
    second = simulate(data, {0: A.BUY, 2: A.SELL})
    assert first == second
    third = BacktestEngine().run(Scripted({0: A.BUY, 2: A.SELL}), cfg(), data)
    assert first.metrics == third.metrics and first.dataset_hash == third.dataset_hash
    assert first.fills[0].order_id != third.fills[0].order_id


def test_utc_normalization():
    c = candles([100])[0]
    other = CandleData(
        **{
            **c.model_dump(),
            "open_time": c.open_time.astimezone(timezone(timedelta(hours=-3))),
            "close_time": c.close_time.astimezone(timezone(timedelta(hours=-3))),
        }
    )
    assert c == other
    with pytest.raises(ValueError):
        CandleData(**{**c.model_dump(), "open_time": c.open_time.replace(tzinfo=None)})


def test_confirmed_overlapping_candle_breaks_t_plus_one():
    data = candles([100, 101, 102, 103])
    data[1] = CandleData(
        **{**data[1].model_dump(), "close_time": data[2].open_time + timedelta(seconds=30)}
    )
    result = simulate(data, {1: A.BUY})
    fill = result.fills[0]
    EVIDENCE["overlap"] = {"signal": fill.signal_time, "execution": fill.execution_time}
    assert fill.execution_time > fill.signal_time


def test_confirmed_valid_capital_and_fee_rejected_by_rounding():
    config = cfg(initial_capital="13", commission_rate=".0478")
    n = D(13) / (1 + config.commission_rate)
    EVIDENCE["rounding"] = {
        "notional": n,
        "fee": n * config.commission_rate,
        "sum": n + n * config.commission_rate,
        "capital": 13,
    }
    result = BacktestEngine().run(Scripted({}), config, candles([100] * 4))
    assert result.metrics.final_equity == 13


def test_confirmed_end_boundary_exceeds_requested_time(memory_app):
    data = candles([100, 100, 101, 102, 103, 104])
    seed(memory_app, data)
    requested = data[4].open_time + timedelta(seconds=30)
    with TestClient(memory_app) as client:
        response = client.post("/api/backtests/run", json=payload(end=requested.isoformat()))
        assert response.status_code == 200
        actual = datetime.fromisoformat(response.json()["dataset_end"])
        EVIDENCE["end_boundary"] = {"requested": requested, "actual": actual}
        assert actual <= requested


def test_confirmed_dataset_hash_omits_close_time():
    data = candles([100] * 4)
    changed = [
        CandleData(**{**c.model_dump(), "close_time": c.close_time - timedelta(milliseconds=1)})
        for c in data
    ]
    a = simulate(data, {0: A.BUY})
    b = simulate(changed, {0: A.BUY})
    assert a.fills[0].signal_time != b.fills[0].signal_time
    EVIDENCE["hash_omission"] = {
        "hash_a": a.dataset_hash,
        "hash_b": b.dataset_hash,
        "different_signal_timestamps": True,
    }
    assert a.dataset_hash != b.dataset_hash


def test_confirmed_chart_independent_scales_hide_amounts():
    import subprocess

    source = (ROOT / "frontend/app/components/backtesting-lab.tsx").read_text()
    function = source[
        source.index("function linePoints(") : source.index("\nexport function BacktestingLab")
    ]
    function = function.replace("values: number[]", "values")
    js = (
        function
        + "\nconsole.log(JSON.stringify([linePoints([1000,950,900]),linePoints([1000,999,998])]))"
    )
    result = json.loads(subprocess.check_output(["node", "-e", js], text=True))
    EVIDENCE["chart"] = {
        "strategy": [1000, 950, 900],
        "benchmark": [1000, 999, 998],
        "coordinates": result,
    }
    assert result[0] != result[1]


def test_confirmed_training_artifacts_not_returned():
    result = simulate(candles([100] * 10), {1: A.BUY, 3: A.SELL}, split_mode="70_30")
    assert result.segment_metrics["training"].execution_count == 2
    EVIDENCE["training_artifacts"] = {
        "training_execution_count": 2,
        "returned_fills": len(result.fills),
    }
    assert len(result.fills) == 2


def test_api_validates_inputs_and_cannot_enable_trading(memory_app):
    with TestClient(memory_app) as client:
        for update in [
            {"initial_capital": "-1"},
            {"commission_rate": ".1001"},
            {"allocation": "0"},
            {"initial_capital": "NaN"},
            {"spread_bps": "Infinity"},
            {"limit": 5001},
            {"live_trading_enabled": True},
            {"start": "2026-01-01T00:00:00"},
        ]:
            assert (
                client.post("/api/backtests/run", json={**payload(), **update}).status_code == 422
            )
        assert client.get("/health").json()["live_trading_enabled"] is False


def test_api_repeat_runs_and_failure_status(memory_app):
    seed(memory_app, candles([100, 100, 102, 99, 103, 98]))
    with TestClient(memory_app) as client:
        first = client.post("/api/backtests/run", json=payload()).json()
        second = client.post("/api/backtests/run", json=payload()).json()
        assert first["backtest_id"] != second["backtest_id"]
        assert (
            first["metrics"] == second["metrics"]
            and first["dataset_hash"] == second["dataset_hash"]
        )
        failed = client.post(
            "/api/backtests/run",
            json={**payload(), "strategy_parameters": {"lookback_period": 200}},
        )
        assert failed.status_code == 422
        assert any(r["status"] == "error" for r in client.get("/api/backtests").json()["runs"])


def test_api_mid_persistence_failure_is_atomic(memory_app):
    seed(memory_app, candles([100, 100, 102, 99, 103, 98]))

    def interrupt(mapper, connection, target):
        raise RuntimeError("audit injected persistence failure")

    event.listen(BacktestEquityPoint, "before_insert", interrupt)
    try:
        with TestClient(memory_app, raise_server_exceptions=False) as client:
            assert client.post("/api/backtests/run", json=payload()).status_code == 500
            rows = client.get("/api/backtests").json()["runs"]
            assert len(rows) == 1 and rows[0]["status"] == "error"
            with memory_app.state.session_factory() as session:
                for model in (BacktestOrder, BacktestFill, BacktestEquityPoint):
                    assert session.scalar(select(func.count()).select_from(model)) == 0
    finally:
        event.remove(BacktestEquityPoint, "before_insert", interrupt)


def test_api_semaphore_returns_429_and_releases(memory_app):
    from app.backtesting.api import run_slot

    with TestClient(memory_app) as client:
        assert run_slot.acquire(blocking=False)
        try:
            assert client.post("/api/backtests/run", json=payload()).status_code == 429
        finally:
            run_slot.release()
        assert (
            client.post(
                "/api/backtests/run", json={**payload(), "strategy_id": "missing"}
            ).status_code
            == 404
        )
        assert client.post("/api/backtests/run", json=payload()).status_code == 422


@pytest.fixture
def temp_pg():
    database_url = os.environ.get("QUANTBOT_AUDIT_DATABASE_URL")
    if not database_url:
        pytest.skip("Set QUANTBOT_AUDIT_DATABASE_URL to a disposable PostgreSQL database")
    pg = create_engine(database_url)
    with pg.connect().execution_options(schema_translate_map={None: "pg_temp"}) as connection:
        Base.metadata.create_all(connection)
        connection.commit()
        yield sessionmaker(bind=connection)
    pg.dispose()


def persist(factory, result, config, strategy):
    repo = BacktestRepository()
    with factory() as session:
        repo.create_running(
            session,
            backtest_id=result.backtest_id,
            config=config,
            config_hash=result.config_hash,
            resolved_parameters=strategy.config_values,
            exchange="binance",
        )
        repo.complete(session, result)
    return repo


def test_postgres_roundtrip_constraints_and_atomic_completion(temp_pg):
    data = candles([100, 100, 110, 120])
    strategy = Scripted({0: A.BUY, 1: A.SELL})
    config = cfg()
    result = BacktestEngine().run(strategy, config, data, backtest_id="pg-normal")
    repo = persist(temp_pg, result, config, strategy)
    with temp_pg() as session:
        run = repo.get(session, result.backtest_id)
        assert run.metrics == result.metrics.model_dump(mode="json")
        fills = repo.list_fills(session, result.backtest_id, offset=0, limit=10)
        assert len(fills) == 2
        for saved, original in zip(fills, result.fills):
            close(saved.quantity, original.quantity, D("1e-18"))
            close(saved.notional, original.notional, D("1e-18"))
            assert saved.execution_time == original.execution_time
        session.add(
            BacktestOrder(
                id="orphan",
                backtest_id="missing",
                action="BUY",
                signal_time=data[0].close_time,
                order_time=data[0].close_time,
                status="REJECTED",
                reason="audit",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    duplicate = result.model_copy(
        update={"backtest_id": "pg-duplicate", "orders": result.orders + [result.orders[0]]}
    )
    with temp_pg() as session:
        repo.create_running(
            session,
            backtest_id="pg-duplicate",
            config=config,
            config_hash=result.config_hash,
            resolved_parameters={},
            exchange="binance",
        )
        with pytest.raises(IntegrityError):
            repo.complete(session, duplicate)
        session.rollback()
        assert repo.get(session, "pg-duplicate").status == "running"
        assert not repo.list_orders(session, "pg-duplicate", offset=0, limit=10)
        repo.fail(session, "pg-duplicate", "audit expected duplicate")
        assert repo.get(session, "pg-duplicate").status == "error"


def test_confirmed_postgres_small_quantity_disappears(temp_pg):
    config = cfg(allocation="1e-18")
    strategy = Scripted({0: A.BUY})
    result = BacktestEngine().run(strategy, config, candles([50000] * 4), backtest_id="pg-tiny")
    repo = persist(temp_pg, result, config, strategy)
    with temp_pg() as session:
        saved = repo.list_fills(session, "pg-tiny", offset=0, limit=10)[0]
        run = repo.get(session, "pg-tiny")
        EVIDENCE["postgres_precision"] = {
            "memory_quantity": result.fills[0].quantity,
            "stored_quantity": saved.quantity,
            "stored_notional": saved.notional,
            "metrics_open_position": run.metrics["open_position"],
        }
        assert saved.quantity > 0


def test_market_correction_changes_history_without_run_snapshot(memory_app):
    data = candles([100, 100, 102, 99, 103, 98])
    seed(memory_app, data)
    with TestClient(memory_app) as client:
        old = client.post("/api/backtests/run", json=payload()).json()
        changed = CandleData(**{**data[2].model_dump(), "close": D(105), "high": D(105)})
        seed(memory_app, [changed])
        new = client.post("/api/backtests/run", json=payload()).json()
        assert old["dataset_hash"] != new["dataset_hash"]
        assert (
            client.get("/api/backtests/" + old["backtest_id"]).json()["dataset_hash"]
            == old["dataset_hash"]
        )
        EVIDENCE["mutable_dataset"] = {
            "old_hash": old["dataset_hash"],
            "new_hash": new["dataset_hash"],
            "code_version": old["strategy_code_version"],
        }


def test_full_batch_interface_does_not_enforce_causal_strategy():
    class FutureAware(Scripted):
        def evaluate(self, data, evaluated_at):
            self.actions = {0: A.BUY} if data[-1].close > data[0].close else {}
            return super().evaluate(data, evaluated_at)

    data = candles([100, 100, 100, 200])
    result = BacktestEngine().run(FutureAware({}), cfg(), data)
    assert len(result.fills) == 1
    EVIDENCE["custom_future_access"] = {
        "fills": len(result.fills),
        "net_return": result.metrics.net_return,
        "scope": "temporary custom strategy, not registered production strategies",
    }


def test_confirmed_corrected_history_leaves_stale_strategy_signal(memory_app):
    from app.strategies.repository import SignalRepository

    data = candles([100, 100, 102, 99])
    strategy = registry.create("donchian_breakout", {"lookback_period": 1})
    evaluator = StrategyEngine()
    with memory_app.state.session_factory() as session:
        evaluator.evaluate(strategy, data, session=session)
        changed = list(data)
        changed[2] = CandleData(**{**data[2].model_dump(), "close": D(98), "low": D(98)})
        second = evaluator.evaluate(strategy, changed, session=session)
        current = next(s for s in second.signals if s.candle_open_time == data[2].open_time)
        saved = next(
            s
            for s in SignalRepository().list(session, exchange="binance")
            if s.candle_open_time.replace(tzinfo=UTC) == data[2].open_time
        )
        EVIDENCE["stale_signal"] = {
            "reevaluated": current.action,
            "saved": saved.action,
            "backtest_uses_saved_signals": False,
        }
        assert saved.action == current.action.value


def test_gross_comparator_depends_on_net_risk_decisions():
    data = candles([100, 100, 100, 100, 200, 200])
    actions = {0: A.BUY, 1: A.SELL, 2: A.BUY, 3: A.SELL}
    costful = simulate(
        data,
        actions,
        initial_capital="10",
        minimum_capital="10",
        allocation="1",
        commission_rate=".1",
        slippage_bps="0",
        spread_bps="0",
    )
    free = simulate(
        data,
        actions,
        initial_capital="10",
        minimum_capital="10",
        allocation="1",
        commission_rate="0",
        slippage_bps="0",
        spread_bps="0",
    )
    EVIDENCE["gross_risk_coupling"] = {
        "reported_gross": costful.metrics.gross_return_before_costs,
        "separate_zero_cost_run": free.metrics.net_return,
        "costful_fills": len(costful.fills),
        "free_fills": len(free.fills),
    }
    assert costful.metrics.gross_return_before_costs == 0 and free.metrics.net_return == 1


def test_postgres_run_interruption_and_missing_composite_fk(temp_pg):
    repo = BacktestRepository()
    config = cfg()
    data = candles([100, 100, 110, 120])
    strategy = Scripted({0: A.BUY, 1: A.SELL})
    result = BacktestEngine().run(strategy, config, data, backtest_id="owned-run")
    persist(temp_pg, result, config, strategy)
    with temp_pg() as session:
        repo.create_running(
            session,
            backtest_id="interrupted",
            config=config,
            config_hash=result.config_hash,
            resolved_parameters={},
            exchange="binance",
        )
    with temp_pg() as session:
        assert repo.get(session, "interrupted").status == "running"
        fill = repo.list_fills(session, "owned-run", offset=0, limit=1)[0]
        fill.backtest_id = "interrupted"
        session.commit()
        order = session.get(BacktestOrder, fill.order_id)
        assert order.backtest_id != fill.backtest_id
        EVIDENCE["persistence_limits"] = {
            "interrupted_status": repo.get(session, "interrupted").status,
            "cross_run_fill_accepted": True,
            "scope": "temporary tables, no normal API path demonstrated",
        }
