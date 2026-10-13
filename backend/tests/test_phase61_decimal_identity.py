"""Phase 6.1 identities must depend on decimal values, not their spelling."""

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.models import EdgeExperiment
from app.edge.identity import canonical_decimal, canonicalize_decimals
from app.edge.runner import EdgeRunner
from app.edge.schemas import EdgeConfig
from app.main import create_app
from app.market_data.repository import CandleRepository
from app.market_data.schemas import CandleData


def _candles() -> list[CandleData]:
    prices = [("100", "100")] * 20 + [
        ("100", "101"),
        ("100", "99"),
        ("200", "200"),
        ("200", "201"),
        ("200", "199"),
        ("100", "100"),
        ("100", "80"),
        ("80", "70"),
        ("70", "100"),
        ("100", "120"),
        ("120", "100"),
        ("100", "80"),
    ]
    start = datetime(2026, 4, 1, tzinfo=UTC)
    return [
        CandleData(
            exchange="binance",
            symbol="BTCUSDT",
            interval="1m",
            open_time=start + timedelta(minutes=index),
            close_time=start + timedelta(minutes=index, seconds=59),
            open=Decimal(opened),
            close=Decimal(closed),
            high=max(Decimal(opened), Decimal(closed)),
            low=min(Decimal(opened), Decimal(closed)),
            volume=Decimal(10),
            is_closed=True,
        )
        for index, (opened, closed) in enumerate(prices)
    ]


def _request(
    *,
    commission: str = "0.001",
    capital: str = "1000",
    strategy: str = "donchian_breakout",
    candidates: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "backtest": {
            "strategy_id": strategy,
            "symbol": "BTCUSDT",
            "interval": "1m",
            "limit": 100,
            "initial_capital": capital,
            "minimum_capital": "10",
            "allocation": "1",
            "commission_rate": commission,
            "spread_bps": "0",
            "slippage_bps": "0",
        },
        "parameter_candidates": candidates or [{"lookback_period": 1}],
        "training_candles": 20,
        "testing_candles": 6,
        "cost_scenarios": [
            {"name": "stress", "commission_rate": "0.002", "spread_bps": "8", "slippage_bps": "9"}
        ],
    }


def _fills(result: dict[str, object]) -> list[dict[str, object]]:
    return [fill for window in result["windows"] for fill in window["fills"]]


def test_equivalent_costs_have_identical_persisted_config_hashes_and_fill_ids(client, app) -> None:
    with app.state.session_factory() as session:
        for candle in _candles():
            CandleRepository().upsert(session, candle)
    plain = _request()
    padded = _request(commission="0.0010", capital="1000.000")
    padded["backtest"].update(
        minimum_capital="10.00", allocation="1.0", spread_bps="0.0", slippage_bps="0.00"
    )
    padded["cost_scenarios"][0].update(
        commission_rate="0.0020", spread_bps="8.00", slippage_bps="9.0"
    )
    first = client.post("/api/edge-evaluations/run", json=plain)
    second = client.post("/api/edge-evaluations/run", json=padded)
    assert first.status_code == second.status_code == 200
    first, second = first.json(), second.json()
    assert first["config"] == second["config"]
    assert first["config_hash"] == second["config_hash"]
    assert first["dataset_hash"] == second["dataset_hash"]
    assert first["config"]["backtest"]["commission_rate"] == "0.001"
    assert first["config"]["cost_scenarios"][0]["spread_bps"] == "8"
    assert _fills(first["result"])
    assert _fills(first["result"]) == _fills(second["result"])
    assert first["result"]["aggregate"] == second["result"]["aggregate"]


def test_equivalent_rsi_thresholds_and_defaults_reproduce_ids() -> None:
    candidates = [{"rsi_period": 2, "oversold": "40", "overbought": "60"}]
    padded = [{"rsi_period": 2, "oversold": "40.0", "overbought": "60.00"}]
    first = EdgeConfig.model_validate(
        _request(strategy="rsi_mean_reversion", candidates=candidates)
    )
    second = EdgeConfig.model_validate(_request(strategy="rsi_mean_reversion", candidates=padded))
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.parameter_candidates == [{"rsi_period": 2, "oversold": "40", "overbought": "60"}]
    original = EdgeRunner().run(first, _candles())
    replayed = EdgeRunner().run(second, _candles())
    assert _fills(original)
    assert original["windows"] == replayed["windows"]
    assert original["aggregate"] == replayed["aggregate"]


def test_nested_decimals_keep_exact_values_and_duplicate_candidates_are_rejected() -> None:
    nested = {
        "costs": [{"fee": Decimal("0.0010"), "size": Decimal("1.2300")}],
        "parameters": ({"threshold": Decimal("40.0")},),
        "label": "40.0",
    }
    normalized = canonicalize_decimals(nested)
    assert normalized == {
        "costs": [{"fee": Decimal("0.001"), "size": Decimal("1.23")}],
        "parameters": ({"threshold": Decimal(40)},),
        "label": "40.0",
    }
    assert normalized["costs"][0]["fee"].as_tuple() == Decimal("0.001").as_tuple()
    assert normalized["parameters"][0]["threshold"].as_tuple() == Decimal(40).as_tuple()
    assert normalized["label"] == nested["label"]
    config = EdgeConfig.model_validate(
        _request(
            strategy="rsi_mean_reversion",
            candidates=[
                {"rsi_period": 2, "oversold": "40", "overbought": "60"},
                {"rsi_period": 2, "oversold": "40.0", "overbought": "60.00"},
            ],
        )
    )
    with pytest.raises(ValueError, match="distinct"):
        EdgeRunner().run(config, _candles())


@pytest.mark.parametrize(
    "first,second",
    [
        ("999999999.000000000000000001", "999999999.0000000000000000010"),
        ("0.000000000000000001", "0.0000000000000000010"),
        ("40.000000000000000001", "40.0000000000000000010"),
        ("1E-1000", "10E-1001"),
        ("-0.000", "0"),
    ],
)
def test_decimal_normalization_is_exact_even_under_low_decimal_context(
    first: str, second: str
) -> None:
    with localcontext() as context:
        context.prec = 6
        one = canonical_decimal(Decimal(first))
        two = canonical_decimal(Decimal(second))
    assert one.as_tuple() == two.as_tuple()
    assert one == Decimal(first)
    if one:
        assert Decimal(str(one)) == Decimal(first)


def test_extreme_capital_and_tiny_fee_keep_fills_and_identity() -> None:
    capital = "999999999.000000000000000001"
    plain = EdgeConfig.model_validate(_request(capital=capital, commission="0.000000000000000001"))
    padded = EdgeConfig.model_validate(
        _request(capital=capital + "0", commission="0.0000000000000000010")
    )
    assert plain.model_dump(mode="json") == padded.model_dump(mode="json")
    assert Decimal(plain.model_dump(mode="json")["backtest"]["initial_capital"]) == Decimal(capital)
    first = EdgeRunner().run(plain, _candles())
    second = EdgeRunner().run(padded, _candles())
    assert _fills(first)
    assert _fills(first) == _fills(second)
    assert first["aggregate"] == second["aggregate"]


def test_persisted_legacy_experiment_keeps_original_config_and_ids(client, app) -> None:
    old_config = _request(commission="0.0010")
    old_result = {
        "windows": [{"fills": [{"order_id": "legacy-fill-id"}]}],
        "aggregate": {"net_return": "0.00"},
    }
    with app.state.session_factory() as session:
        session.add(
            EdgeExperiment(
                id="legacy-decimal-identity",
                status="completed",
                strategy_id="donchian_breakout",
                config=old_config,
                config_hash="old-config-hash",
                dataset_hash="old-dataset-hash",
                candle_snapshot=[],
                code_version="b53651292d05813a51c69fd99f5e5763226cb8dd",
                code_provenance="verified_checkout",
                result=old_result,
            )
        )
        session.commit()
    response = client.get("/api/edge-evaluations/legacy-decimal-identity")
    assert response.status_code == 200
    historical = response.json()
    assert historical["config"] == old_config
    assert historical["config_hash"] == "old-config-hash"
    assert historical["result"] == old_result
    assert historical["result"]["windows"][0]["fills"][0]["order_id"] == "legacy-fill-id"


def test_postgres_decimal_identity_and_snapshot_round_trip() -> None:
    url = os.environ.get("QUANTBOT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set QUANTBOT_TEST_DATABASE_URL to a migrated, disposable PostgreSQL database")
    app = create_app(Settings(database_url=url, log_level="ERROR"))
    symbol = "PHASE61CANONUSDT"
    with app.state.session_factory() as session:
        for candle in _candles():
            CandleRepository().upsert(session, candle.model_copy(update={"symbol": symbol}))
    first_request = _request(commission="0.001")
    second_request = _request(commission="0.0010")
    for request in (first_request, second_request):
        request["backtest"]["symbol"] = symbol
    with TestClient(app) as client:
        first_response = client.post("/api/edge-evaluations/run", json=first_request)
        second_response = client.post("/api/edge-evaluations/run", json=second_request)
        assert first_response.status_code == second_response.status_code == 200
        first, second = first_response.json(), second_response.json()
        assert first["config"] == second["config"]
        assert first["config_hash"] == second["config_hash"]
        assert _fills(first["result"]) == _fills(second["result"])
        snapshot = client.get(f"/api/edge-evaluations/{second['experiment_id']}/candles").json()
        replayed = EdgeRunner().run(
            EdgeConfig.model_validate(second["config"]),
            [CandleData.model_validate(item) for item in snapshot["candles"]],
        )
        assert _fills(replayed) == _fills(second["result"])
        with app.state.session_factory() as session:
            stored = session.get(EdgeExperiment, second["experiment_id"])
            assert stored is not None
            assert stored.config == second["config"]
            assert stored.config_hash == second["config_hash"]
    app.state.engine.dispose()
