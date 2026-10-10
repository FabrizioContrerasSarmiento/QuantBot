"""Real PostgreSQL checks against an explicitly selected disposable database."""

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.backtesting.api import repository as backtest_repository
from app.backtesting.schemas import BacktestConfig
from app.config import Settings
from app.db.models import BacktestCandle, BacktestFill, BacktestRun
from app.main import create_app
from app.market_data.repository import CandleRepository
from app.market_data.schemas import CandleData


@pytest.fixture
def pg_client():
    url = os.environ.get("QUANTBOT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set QUANTBOT_TEST_DATABASE_URL to a migrated, disposable PostgreSQL database")
    app = create_app(Settings(database_url=url, log_level="ERROR"))
    with TestClient(app) as client:
        yield client, app


def price_candle(index: int, price: int) -> CandleData:
    opened = datetime(2026, 10, 10, tzinfo=UTC) + timedelta(minutes=index)
    value = Decimal(price)
    return CandleData(
        exchange="binance",
        symbol="PHASE41BTCUSDT",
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


def test_h07_rejected_tiny_quantity_has_no_postgres_fill(pg_client) -> None:
    client, app = pg_client
    with app.state.session_factory() as session:
        for index, price in enumerate([50000, 50002, 50000, 50000]):
            CandleRepository().upsert(
                session, price_candle(index, price).model_copy(update={"symbol": "PHASE41TINY"})
            )

    response = client.post(
        "/api/backtests/run",
        json={
            "strategy_id": "donchian_breakout",
            "strategy_parameters": {"lookback_period": 1},
            "symbol": "PHASE41TINY",
            "interval": "1m",
            "limit": 4,
            "allocation": "1e-18",
            "initial_capital": "1000",
        },
    )
    assert response.status_code == 422
    assert "below persisted precision" in response.json()["detail"]
    with app.state.session_factory() as session:
        failed = session.scalars(
            select(BacktestRun)
            .where(BacktestRun.symbol == "PHASE41TINY")
            .order_by(BacktestRun.created_at.desc())
        ).first()
        assert failed is not None and failed.status == "error"
        assert backtest_repository.list_fills(session, failed.id, offset=0, limit=10) == []


def test_h05_h06_postgres_snapshots_and_segments(pg_client) -> None:
    client, app = pg_client
    with app.state.session_factory() as session:
        for index, price in enumerate([100, 100, 102, 99, 103, 98, 104, 100, 105, 99]):
            CandleRepository().upsert(session, price_candle(index, price))

    response = client.post(
        "/api/backtests/run",
        json={
            "strategy_id": "donchian_breakout",
            "strategy_parameters": {"lookback_period": 1},
            "symbol": "PHASE41BTCUSDT",
            "interval": "1m",
            "limit": 10,
            "split_mode": "70_30",
        },
    )
    assert response.status_code == 200, response.text
    run = response.json()
    run_id = run["backtest_id"]
    assert run["strategy_code_version"] != "phase4-v1"
    assert len(client.get(f"/api/backtests/{run_id}/candles").json()["candles"]) == 10
    training = client.get(f"/api/backtests/{run_id}/trades?segment=training").json()
    testing = client.get(f"/api/backtests/{run_id}/trades?segment=testing").json()
    assert len(training["fills"]) == run["segment_metrics"]["training"]["execution_count"]
    assert len(testing["fills"]) == run["segment_metrics"]["testing"]["execution_count"]
    with app.state.session_factory() as session:
        assert (
            len(
                session.scalars(
                    select(BacktestCandle).where(BacktestCandle.backtest_id == run_id)
                ).all()
            )
            == 10
        )
        fills = session.scalars(
            select(BacktestFill).where(BacktestFill.backtest_id == run_id)
        ).all()
        assert {fill.segment for fill in fills} <= {"training", "testing"}
        assert fills

        other_run_id = str(uuid4())
        backtest_repository.create_running(
            session,
            backtest_id=other_run_id,
            config=BacktestConfig(
                strategy_id="donchian_breakout",
                strategy_parameters={"lookback_period": 1},
                symbol="PHASE41BTCUSDT",
                interval="1m",
            ),
            config_hash="phase41-integrity-test",
            resolved_parameters={"lookback_period": 1},
            exchange="binance",
        )
        fill_id = fills[0].id
        fills[0].backtest_id = other_run_id
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()
        assert session.get(BacktestFill, fill_id).backtest_id == run_id


def test_h08_postgres_correction_invalidates_and_revisions_signal(pg_client) -> None:
    client, app = pg_client
    source = [
        price_candle(index, price).model_copy(update={"symbol": "PHASE41SIGNAL"})
        for index, price in enumerate([100, 100, 102, 99])
    ]
    with app.state.session_factory() as session:
        for item in source:
            CandleRepository().upsert(session, item)
    request = {
        "strategy_id": "donchian_breakout",
        "parameters": {"lookback_period": 1},
        "symbol": "PHASE41SIGNAL",
        "interval": "1m",
        "limit": 4,
    }
    assert client.post("/api/strategies/evaluate", json=request).status_code == 200
    before = client.get("/api/strategies/signals?symbol=PHASE41SIGNAL").json()["signals"]
    buy = next(row for row in before if row["candle_open_time"] == source[2].open_time.isoformat())
    assert buy["action"] == "BUY"
    correction = source[2].model_copy(update={"close": Decimal(98), "low": Decimal(97)})
    with app.state.session_factory() as session:
        CandleRepository().upsert(session, correction)
    stale = client.get("/api/strategies/signals?symbol=PHASE41SIGNAL").json()["signals"]
    assert all(row["id"] != buy["id"] for row in stale)
    assert client.post("/api/strategies/evaluate", json=request).status_code == 200
    current = client.get("/api/strategies/signals?symbol=PHASE41SIGNAL").json()["signals"]
    assert next(row for row in current if row["id"] == buy["id"])["action"] == "SELL"
    revisions = client.get(f"/api/strategies/signals/{buy['id']}/revisions").json()["revisions"]
    assert revisions[-1]["action"] == "BUY"
