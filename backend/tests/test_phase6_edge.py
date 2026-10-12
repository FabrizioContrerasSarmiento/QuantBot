"""Walk-forward leakage, boundary, cost, and persistence regressions."""

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.backtesting.engine import BacktestEngine
from app.backtesting.schemas import BacktestConfig
from app.config import Settings
from app.db.models import EdgeExperiment
from app.edge.runner import EdgeRunner
from app.edge.schemas import CostScenario, EdgeConfig
from app.main import create_app
from app.market_data.repository import CandleRepository
from app.market_data.schemas import CandleData
from app.strategies.registry import registry


def history(count: int = 100) -> list[CandleData]:
    result = []
    for index in range(count):
        price = Decimal(120 if index % 12 < 6 else 80)
        open_time = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=index)
        result.append(
            CandleData(
                exchange="binance",
                symbol="BTCUSDT",
                interval="1m",
                open_time=open_time,
                close_time=open_time + timedelta(seconds=59),
                open=price,
                high=price + 1,
                low=price - 1,
                close=price,
                volume=Decimal(10),
                is_closed=True,
            )
        )
    return result


def config(*, candidates: list[dict[str, object]] | None = None) -> EdgeConfig:
    return EdgeConfig(
        backtest=BacktestConfig(strategy_id="donchian_breakout", limit=100),
        parameter_candidates=candidates or [{"lookback_period": 2}, {"lookback_period": 4}],
        training_candles=40,
        testing_candles=20,
        cost_scenarios=[
            CostScenario(
                name="stress",
                commission_rate=Decimal("0.005"),
                spread_bps=Decimal(20),
                slippage_bps=Decimal(30),
            )
        ],
    )


def test_chronology_selection_and_t_plus_one_no_cross_boundary_fills() -> None:
    sample = history()
    result = EdgeRunner().run(config(), sample)
    assert len(result["windows"]) == 3
    assert [row["testing_indices"] for row in result["windows"]] == [[40, 60], [60, 80], [80, 100]]
    assert result["aggregate"]["execution_count"] == sum(
        len(row["fills"]) for row in result["windows"]
    )
    all_ids = [fill["order_id"] for row in result["windows"] for fill in row["fills"]]
    assert len(all_ids) == len(set(all_ids))
    for row in result["windows"]:
        assert row["training_end"] < row["testing_start"]
        for fill in row["fills"]:
            assert row["testing_start"] < fill["execution_time"] <= row["testing_end"]
            assert fill["signal_time"] < fill["execution_time"]

    changed = sample[:40] + [
        CandleData.model_validate(
            {
                **item.model_dump(),
                "open": Decimal(100),
                "high": Decimal(101),
                "low": Decimal(99),
                "close": Decimal(100),
            }
        )
        for item in sample[40:]
    ]
    altered = EdgeRunner().run(config(), changed)
    assert (
        result["windows"][0]["selected_parameters"] == altered["windows"][0]["selected_parameters"]
    )
    assert (
        result["windows"][0]["candidate_training_scores"]
        == altered["windows"][0]["candidate_training_scores"]
    )


@pytest.mark.parametrize(
    "strategy_id,parameters",
    [
        ("moving_average_crossover", {"fast_period": 2, "slow_period": 4}),
        ("rsi_mean_reversion", {"rsi_period": 2, "oversold": 40, "overbought": 60}),
        ("donchian_breakout", {"lookback_period": 2}),
    ],
)
def test_existing_strategy_signals_are_prefix_invariant(strategy_id, parameters) -> None:
    strategy = registry.create(strategy_id, parameters)
    sample = history(36)
    for prefix in range(strategy.minimum_history + 1, len(sample)):
        past = strategy.evaluate(sample[:prefix], sample[prefix - 1].close_time)
        future = strategy.evaluate(sample, sample[-1].close_time)
        assert [signal.action for signal in past] == [signal.action for signal in future[:prefix]]
        assert [signal.metadata for signal in past] == [
            signal.metadata for signal in future[:prefix]
        ]


def test_stressed_costs_small_sample_and_negative_results_are_reported() -> None:
    result = EdgeRunner().run(config(candidates=[{"lookback_period": 2}]), history())
    assert Decimal(result["cost_scenarios"]["stress"]) < Decimal(result["cost_scenarios"]["base"])
    assert result["aggregate"]["closed_trade_count"] > 0
    assert "small_sample_fewer_than_30_closed_trades" in result["warnings"]
    assert result["windows"][0]["testing"]["net_expectancy_per_closed_trade"] is not None


def test_insufficient_data_and_duplicates_rejected() -> None:
    with pytest.raises(ValueError, match="insufficient closed candles"):
        EdgeRunner().run(config(), history(50))
    with pytest.raises(ValueError, match="distinct"):
        EdgeRunner().run(config(candidates=[{"lookback_period": 2}] * 2), history())
    with pytest.raises(ValueError, match="gap"):
        EdgeRunner().run(config(), history()[:20] + history()[21:])


def test_api_persists_snapshot_negative_or_positive_results_and_repeat_warning(client, app) -> None:
    repository = CandleRepository()
    with app.state.session_factory() as session:
        for item in history():
            repository.upsert(session, item)
    payload = config().model_dump(mode="json")
    response = client.post("/api/edge-evaluations/run", json=payload)
    assert response.status_code == 200, response.text
    first = response.json()
    assert first["status"] == "completed"
    assert Decimal(first["result"]["aggregate"]["net_return"]) < 0
    assert first["result"]["dataset_hash"] == first["dataset_hash"]
    snapshot = client.get(f"/api/edge-evaluations/{first['experiment_id']}/candles").json()
    assert len(snapshot["candles"]) == 100
    restored = [CandleData.model_validate(item) for item in snapshot["candles"]]
    assert BacktestEngine._dataset_hash(restored) == first["dataset_hash"]
    reproduced = EdgeRunner().run(config(), restored)
    assert reproduced["aggregate"] == first["result"]["aggregate"]
    assert reproduced["windows"] == first["result"]["windows"]
    second = client.post("/api/edge-evaluations/run", json=payload)
    assert second.status_code == 200, second.text
    assert (
        "repeated_experiment_on_same_dataset_selection_bias" in second.json()["result"]["warnings"]
    )
    with app.state.session_factory() as session:
        records = session.scalars(select(EdgeExperiment)).all()
        assert len(records) == 2
        assert all(row.result is not None and row.candle_snapshot is not None for row in records)


def test_postgres_experiment_round_trip_on_disposable_database() -> None:
    url = os.environ.get("QUANTBOT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set QUANTBOT_TEST_DATABASE_URL to a migrated, disposable PostgreSQL database")
    app = create_app(Settings(database_url=url, log_level="ERROR"))
    symbol = "PHASE6BTCUSDT"
    with app.state.session_factory() as session:
        for item in history():
            CandleRepository().upsert(session, item.model_copy(update={"symbol": symbol}))
    payload = config().model_dump(mode="json")
    payload["backtest"]["symbol"] = symbol
    with TestClient(app) as client:
        response = client.post("/api/edge-evaluations/run", json=payload)
        assert response.status_code == 200, response.text
        experiment = response.json()
        stored = client.get(f"/api/edge-evaluations/{experiment['experiment_id']}").json()
        snapshot = client.get(f"/api/edge-evaluations/{experiment['experiment_id']}/candles").json()
        assert stored["dataset_hash"] == experiment["result"]["dataset_hash"]
        assert (
            BacktestEngine._dataset_hash(
                [CandleData.model_validate(item) for item in snapshot["candles"]]
            )
            == stored["dataset_hash"]
        )
        assert stored["result"]["aggregate"]["window_count"] == 3
