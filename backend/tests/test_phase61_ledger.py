"""Adversarial reproductions of F6-01 through F6-05 and fold handoffs."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.backtesting.schemas import BacktestConfig, OrderStatus
from app.edge.ledger import ScheduledWindow, simulate_oos
from app.edge.runner import EdgeRunner
from app.edge.schemas import EdgeConfig
from app.market_data.repository import CandleRepository
from app.market_data.schemas import CandleData
from app.strategies.registry import registry


def candles(pairs: list[tuple[str, str]], *, prefix: int = 20) -> list[CandleData]:
    values = [("100", "100")] * prefix + pairs
    result = []
    for index, (opened, closed) in enumerate(values):
        opening = Decimal(opened)
        closing = Decimal(closed)
        start = datetime(2026, 2, 1, tzinfo=UTC) + timedelta(minutes=index)
        result.append(
            CandleData(
                exchange="binance",
                symbol="BTCUSDT",
                interval="1m",
                open_time=start,
                close_time=start + timedelta(seconds=59),
                open=opening,
                high=max(opening, closing),
                low=min(opening, closing),
                close=closing,
                volume=Decimal(10),
                is_closed=True,
            )
        )
    return result


def experiment(
    *,
    capital: str = "1000",
    minimum: str = "10",
    commission: str = "0",
    testing: int = 3,
    strategy: str = "donchian_breakout",
    candidates: list[dict[str, object]] | None = None,
    training: int = 20,
) -> EdgeConfig:
    return EdgeConfig(
        backtest=BacktestConfig(
            strategy_id=strategy,
            initial_capital=Decimal(capital),
            minimum_capital=Decimal(minimum),
            allocation=Decimal(1),
            commission_rate=Decimal(commission),
            spread_bps=Decimal(0),
            slippage_bps=Decimal(0),
            limit=100,
        ),
        parameter_candidates=candidates or [{"lookback_period": 1}],
        training_candles=training,
        testing_candles=testing,
        cost_scenarios=[
            {
                "name": "stress",
                "commission_rate": Decimal(commission) + Decimal("0.001"),
                "spread_bps": Decimal(0),
                "slippage_bps": Decimal(0),
            }
        ],
    )


def test_f601_open_position_is_carried_and_boundary_sell_pays_costs() -> None:
    sample = candles([("100", "100"), ("101", "101"), ("100", "100.125")] * 2)
    result = EdgeRunner().run(experiment(capital="1001", commission="0.001"), sample)
    first, second = result["windows"]
    assert Decimal(result["aggregate"]["net_return"]) < 0
    assert Decimal(result["aggregate"]["final_equity"]) == Decimal("999.249500499500499500")
    assert first["pending_action_at_end"] == "SELL"
    assert second["fills"][0]["action"] == "SELL"
    assert datetime.fromisoformat(second["fills"][0]["signal_time"]) == sample[22].close_time
    assert datetime.fromisoformat(second["fills"][0]["execution_time"]) == sample[23].open_time
    assert Decimal(second["fills"][0]["commission"]) == Decimal(1)
    assert Decimal(second["fills"][0]["cash_before"]) == Decimal(first["equity"][-1]["cash"])
    assert Decimal(second["fills"][0]["position_before"]) == Decimal(
        first["equity"][-1]["asset_quantity"]
    )
    assert result["aggregate"]["execution_count"] == sum(
        len(window["fills"]) for window in result["windows"]
    )
    assert Decimal(result["cost_scenarios"]["stress"]) < Decimal(result["cost_scenarios"]["base"])


def test_f602_cash_below_minimum_cannot_reappear_at_next_fold() -> None:
    sample = candles(
        [
            ("100", "101"),
            ("100", "50"),
            ("50", "50"),
            ("50", "50"),
            ("50", "51"),
            ("50", "100"),
            ("100", "49"),
            ("100", "100"),
        ]
    )
    result = EdgeRunner().run(experiment(minimum="900", testing=4), sample)
    first, second = result["windows"]
    assert Decimal(first["testing"]["final_equity"]) == Decimal(500)
    assert Decimal(second["starting_equity"]) == Decimal(500)
    assert second["fills"] == []
    assert any(order["status"] == "REJECTED" for order in second["orders"])
    assert Decimal(result["aggregate"]["final_equity"]) == Decimal(500)
    assert Decimal(result["aggregate"]["net_return"]) == Decimal("-0.5")


def test_f603_profit_factor_and_expectancy_use_same_funded_ledger() -> None:
    sample = candles(
        [
            ("100", "101"),
            ("100", "99"),
            ("200", "200"),
            ("200", "201"),
            ("200", "199"),
            ("100", "100"),
        ]
    )
    result = EdgeRunner().run(experiment(), sample)
    first, second = result["windows"]
    assert [
        Decimal(first["testing"]["final_equity"]),
        Decimal(second["testing"]["final_equity"]),
    ] == [Decimal(2000), Decimal(1000)]
    realized = [
        Decimal(fill["realized_pnl"])
        for row in result["windows"]
        for fill in row["fills"]
        if fill["action"] == "SELL"
    ]
    assert realized == [Decimal(1000), Decimal(-1000)]
    aggregate = result["aggregate"]
    assert Decimal(aggregate["net_return"]) == Decimal(0)
    assert Decimal(aggregate["profit_factor"]) == Decimal(1)
    assert Decimal(aggregate["net_expectancy_per_closed_trade"]) == Decimal(0)
    assert Decimal(aggregate["win_rate"]) == Decimal("0.5")
    assert aggregate["closed_trade_count"] == 2


def test_f604_unused_tail_still_counts_overlapping_oos_attempt(client, app) -> None:
    data = candles([("100", "101"), ("100", "99"), ("100", "100")] * 2)
    config = experiment()
    with app.state.session_factory() as session:
        for candle in data:
            CandleRepository().upsert(session, candle)
    first = client.post("/api/edge-evaluations/run", json=config.model_dump(mode="json"))
    assert first.status_code == 200, first.text
    with app.state.session_factory() as session:
        CandleRepository().upsert(session, candles([("100", "101")] * 7)[-1])
    second = client.post("/api/edge-evaluations/run", json=config.model_dump(mode="json"))
    assert second.status_code == 200, second.text
    before, after = first.json(), second.json()
    assert before["dataset_hash"] != after["dataset_hash"]
    assert before["result"]["evaluated_dataset_hash"] == after["result"]["evaluated_dataset_hash"]
    assert before["result"]["aggregate"] == after["result"]["aggregate"]
    assert after["result"]["previous_attempts"] == 1
    assert "repeated_experiment_on_overlapping_oos_selection_bias" in after["result"]["warnings"]
    # An edit inside the used training prefix changes both hashes, but the OOS
    # dates still overlap earlier experiments on the same market.
    with app.state.session_factory() as session:
        CandleRepository().upsert(
            session, data[1].model_copy(update={"close": Decimal(101), "high": Decimal(101)})
        )
    third = client.post("/api/edge-evaluations/run", json=config.model_dump(mode="json"))
    assert third.status_code == 200, third.text
    newest = third.json()
    assert newest["result"]["evaluated_dataset_hash"] != before["result"]["evaluated_dataset_hash"]
    assert newest["result"]["previous_attempts"] == 2
    assert "repeated_experiment_on_overlapping_oos_selection_bias" in newest["result"]["warnings"]


def test_f605_resolved_configuration_reproduces_fills_and_ids(client, app) -> None:
    data = candles(
        [(str(100 + (index % 8) * 2), str(100 + ((index + 1) % 8) * 2)) for index in range(30)],
        prefix=40,
    )
    with app.state.session_factory() as session:
        for candle in data:
            CandleRepository().upsert(session, candle)
    request = experiment(
        strategy="moving_average_crossover",
        candidates=[{"fast_period": 2, "slow_period": 4}],
        training=40,
        testing=10,
    ).model_dump(mode="json")
    # Simulate a caller that omits a default, not a caller that submits the resolved model.
    del request["parameter_candidates"][0]["ma_type"]
    response = client.post("/api/edge-evaluations/run", json=request)
    assert response.status_code == 200, response.text
    persisted = response.json()
    assert persisted["config"]["parameter_candidates"] == [
        {"fast_period": 2, "slow_period": 4, "ma_type": "SMA"}
    ]
    stored = client.get(f"/api/edge-evaluations/{persisted['experiment_id']}/candles").json()
    restored = [CandleData.model_validate(item) for item in stored["candles"]]
    replayed = EdgeRunner().run(EdgeConfig.model_validate(persisted["config"]), restored)
    original_ids = [
        fill["order_id"] for window in persisted["result"]["windows"] for fill in window["fills"]
    ]
    replayed_ids = [fill["order_id"] for window in replayed["windows"] for fill in window["fills"]]
    assert original_ids
    assert original_ids == replayed_ids
    assert persisted["result"]["windows"] == replayed["windows"]


def test_invalid_backtest_still_reports_validation_error(client) -> None:
    request = experiment().model_dump(mode="json")
    del request["backtest"]
    response = client.post("/api/edge-evaluations/run", json=request)
    assert response.status_code == 422


def test_parameter_change_honors_prior_pending_signal_at_next_open() -> None:
    sample = candles(
        [
            ("100", "100"),
            ("100", "100"),
            ("100", "101"),
            ("102", "102"),
            ("102", "102"),
            ("102", "102"),
        ]
    )
    old = registry.create("donchian_breakout", {"lookback_period": 1})
    new = registry.create("donchian_breakout", {"lookback_period": 3})
    schedule = [ScheduledWindow(0, 20, 23, old), ScheduledWindow(3, 23, 26, new)]
    from app.backtesting.engine import BacktestEngine

    ledger = simulate_oos(BacktestEngine(), experiment().backtest, sample, schedule, "switch")
    assert ledger.windows[0].pending_action_at_end == "BUY"
    assert ledger.windows[0].fills == []
    assert ledger.windows[1].fills[0].signal_time == sample[22].close_time
    assert ledger.windows[1].fills[0].execution_time == sample[23].open_time
    assert ledger.windows[1].fills[0].order_id == BacktestEngine._order_id(
        "switch:0:base", old.evaluate(sample[:23], sample[22].close_time)[-1]
    )
    assert ledger.windows[1].starting_equity == Decimal(1000)
    assert ledger.windows[1].metrics.open_position


def test_parameter_change_carries_open_position_and_charges_pending_sale() -> None:
    sample = candles([("100", "100"), ("101", "101"), ("100", "100.125")] * 2)
    old = registry.create("donchian_breakout", {"lookback_period": 1})
    new = registry.create("donchian_breakout", {"lookback_period": 3})
    schedule = [ScheduledWindow(0, 20, 23, old), ScheduledWindow(3, 23, 26, new)]
    from app.backtesting.engine import BacktestEngine

    ledger = simulate_oos(
        BacktestEngine(),
        experiment(capital="1001", commission="0.001").backtest,
        sample,
        schedule,
        "switch_with_position",
    )
    assert ledger.windows[0].metrics.open_position
    assert ledger.windows[0].pending_action_at_end == "SELL"
    sold = ledger.windows[1].fills[0]
    assert sold.action.value == "SELL"
    assert sold.execution_time == sample[23].open_time
    assert sold.position_before == ledger.windows[0].equity[-1].asset_quantity
    assert sold.commission == Decimal(1)
    assert sold.realized_pnl < 0


def test_future_test_candle_cannot_change_earlier_selection_or_fills() -> None:
    sample = candles([("100", "101"), ("100", "99"), ("200", "200")] * 2)
    config = experiment(candidates=[{"lookback_period": 1}, {"lookback_period": 2}])
    original = EdgeRunner().run(config, sample)
    late = sample[-1].model_copy(
        update={
            "open": Decimal(1000),
            "high": Decimal(1000),
            "low": Decimal(1),
            "close": Decimal(1),
        }
    )
    changed = EdgeRunner().run(config, [*sample[:-1], late])
    for before, after in zip(original["windows"], changed["windows"], strict=True):
        assert before["selected_parameters"] == after["selected_parameters"]
        assert before["candidate_training_scores"] == after["candidate_training_scores"]

    # Full-snapshot identity deliberately changes the order IDs; the past actions do not.
    def prior_actions(result):
        return [
            (fill["action"], fill["execution_time"], fill["quantity"])
            for window in result["windows"]
            for fill in window["fills"]
            if datetime.fromisoformat(fill["execution_time"]) < sample[-1].open_time
        ]

    assert prior_actions(original) == prior_actions(changed)


def test_final_pending_action_has_no_fill_without_next_oos_candle() -> None:
    sample = candles([("100", "100"), ("100", "100"), ("100", "101")])
    result = EdgeRunner().run(experiment(), sample)
    assert result["windows"][0]["fills"] == []
    assert result["windows"][0]["orders"][-1]["status"] == OrderStatus.UNFILLED_NO_NEXT_CANDLE
    assert result["aggregate"]["execution_count"] == 0
