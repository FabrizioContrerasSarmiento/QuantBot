from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.market_data.repository import CandleRepository
from app.market_data.schemas import CandleData


def seed_history(app, count: int = 12) -> None:
    repository = CandleRepository()
    with app.state.session_factory() as session:
        for index in range(count):
            open_time = datetime(2026, 3, 1, tzinfo=UTC) + timedelta(minutes=index)
            price = Decimal(100 + (index % 4) * 2)
            repository.upsert(
                session,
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
                ),
            )


def request_payload() -> dict[str, object]:
    return {
        "strategy_id": "donchian_breakout",
        "strategy_parameters": {"lookback_period": 2},
        "symbol": "BTCUSDT",
        "interval": "1m",
        "limit": 50,
        "initial_capital": "1000",
        "allocation": "0.95",
        "commission_rate": "0.001",
        "slippage_bps": "5",
        "spread_bps": "2",
    }


def test_backtest_persists_and_all_endpoints_recover_results(client, app) -> None:
    seed_history(app)

    response = client.post("/api/backtests/run", json=request_payload())
    assert response.status_code == 200
    run = response.json()
    backtest_id = run["backtest_id"]

    listing = client.get("/api/backtests?limit=10")
    detail = client.get(f"/api/backtests/{backtest_id}")
    trades = client.get(f"/api/backtests/{backtest_id}/trades")
    equity = client.get(f"/api/backtests/{backtest_id}/equity")

    assert run["status"] == "completed"
    assert run["dataset_hash"]
    assert listing.json()["runs"][0]["backtest_id"] == backtest_id
    assert detail.json()["metrics"] == run["metrics"]
    assert len(trades.json()["fills"]) > 0
    assert len(equity.json()["equity"]) == 12
    assert trades.json()["fills"][0]["execution_time"] > trades.json()["fills"][0]["signal_time"]


def test_backtest_api_persists_failure_and_validates_inputs(client, app) -> None:
    seed_history(app, count=3)
    payload = request_payload()
    payload["strategy_parameters"] = {"lookback_period": 20}

    failed = client.post("/api/backtests/run", json=payload)
    invalid = client.post(
        "/api/backtests/run", json={**request_payload(), "initial_capital": "-1"}
    )
    runs = client.get("/api/backtests").json()["runs"]

    assert failed.status_code == 422
    assert invalid.status_code == 422
    assert runs[0]["status"] == "error"
    assert "insufficient history" in runs[0]["error"]


def test_backtest_endpoints_bound_pagination_and_missing_ids(client) -> None:
    assert client.get("/api/backtests?limit=101").status_code == 422
    assert client.get("/api/backtests/missing").status_code == 404
    assert client.get("/api/backtests/missing/trades").status_code == 404
    assert client.get("/api/backtests/missing/equity").status_code == 404
