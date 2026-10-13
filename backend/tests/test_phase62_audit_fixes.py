"""Independent audit regressions for holdout, resource budget and summary loading."""

import multiprocessing
import os
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select

from app.backtesting.engine import BacktestEngine
from app.backtesting.schemas import BacktestConfig
from app.config import Settings
from app.db.models import BacktestRun, EdgeExperiment, MarketCandle
from app.edge.budget import MAX_RESEARCH_WORK_UNITS, check_research_budget, estimated_work
from app.edge.runner import EdgeRunner
from app.edge.schemas import EdgeConfig
from app.edge.worker import run_with_timeout
from app.main import create_app
from app.market_data.history_import import import_month_archive
from app.market_data.repository import CandleRepository
from app.market_data.schemas import CandleData
from app.research_policy import HOLDOUT_START, check_research_candles
from app.strategies.registry import registry
from tests.test_historical_research import parse


def candles(start: datetime, interval: str = "1m", count: int = 60) -> list[CandleData]:
    step = timedelta(minutes={"1m": 1, "5m": 5, "1h": 60, "4h": 240}[interval])
    return [
        CandleData(
            exchange="binance",
            symbol="BTCUSDT",
            interval=interval,
            open_time=start + index * step,
            close_time=start + (index + 1) * step - timedelta(microseconds=1),
            open=100,
            high=101,
            low=99,
            close=100,
            volume=10,
            is_closed=True,
        )
        for index in range(count)
    ]


def request(interval: str = "1m", end: str = "2026-07-01T00:00:00Z") -> dict:
    return {
        "backtest": {
            "strategy_id": "donchian_breakout",
            "interval": interval,
            "limit": 60,
            "end": end,
        },
        "parameter_candidates": [{"lookback_period": 2}],
        "training_candles": 40,
        "testing_candles": 20,
        "cost_scenarios": [
            {"name": "stress", "commission_rate": "0.002", "spread_bps": "5", "slippage_bps": "10"}
        ],
    }


def test_exact_cutoff_and_timezone_are_rejected_for_every_research_interval():
    for interval in ("1m", "5m", "1h", "4h"):
        at_cutoff = CandleData(
            exchange="binance",
            symbol="BTCUSDT",
            interval=interval,
            open_time=HOLDOUT_START - timedelta(seconds=30),
            close_time=HOLDOUT_START,
            open=100,
            high=101,
            low=99,
            close=100,
            volume=10,
            is_closed=True,
        )
        with pytest.raises(ValueError, match="holdout"):
            check_research_candles([at_cutoff])
        with pytest.raises(ValueError, match="holdout"):
            EdgeConfig.model_validate(request(interval, "2026-07-01T02:00:00+01:00"))
        assert EdgeConfig.model_validate(request(interval)).backtest.end == HOLDOUT_START


@pytest.mark.parametrize("interval", ["1m", "5m", "1h", "4h"])
def test_research_market_rest_and_websocket_exclude_reserved_candles(client, app, interval):
    step = timedelta(minutes={"1m": 1, "5m": 5, "1h": 60, "4h": 240}[interval])
    before = candles(HOLDOUT_START - 2 * step, interval, 1)[0]
    after = candles(HOLDOUT_START, interval, 1)[0]
    with app.state.session_factory() as session:
        for candle in (before, after):
            CandleRepository().upsert(session, candle)
    research = client.get(f"/api/market/candles?interval={interval}&purpose=research")
    operational = client.get(f"/api/market/candles?interval={interval}")
    assert research.status_code == operational.status_code == 200
    assert [row["open_time"] for row in research.json()["candles"]] == [
        before.open_time.isoformat()
    ]
    assert len(operational.json()["candles"]) == 2
    assert (
        client.get(
            f"/api/market/candles?interval={interval}&purpose=research&end=2026-07-02T00:00:00Z"
        ).status_code
        == 422
    )
    with client.websocket_connect(f"/ws/market?interval={interval}&purpose=research") as socket:
        assert socket.receive_json()["data"]["open_time"] == before.open_time.isoformat()
    with client.websocket_connect(f"/ws/market?interval={interval}") as socket:
        assert socket.receive_json()["data"]["open_time"] == after.open_time.isoformat()


def test_runner_engine_and_direct_import_reject_reserved_data(monkeypatch, app):
    future = candles(HOLDOUT_START, count=60)
    config = EdgeConfig.model_validate(request())
    strategy = registry.create("donchian_breakout", {"lookback_period": 2})
    monkeypatch.setattr(strategy, "evaluate", lambda *_: pytest.fail("strategy reached holdout"))
    with pytest.raises(ValueError, match="holdout"):
        EdgeRunner().run(config, future)
    with pytest.raises(ValueError, match="holdout"):
        BacktestEngine().run(strategy, config.backtest, future)
    with pytest.raises(ValueError, match="holdout"):
        BacktestEngine().run(strategy, BacktestConfig(strategy_id="donchian_breakout"), future)
    archive = parse()
    forged = replace(archive, candles=tuple(future), month="2026-07")
    with pytest.raises(ValueError, match="holdout"):
        import_month_archive(app.state.session_factory, forged)


def test_api_rejects_unexpected_reserved_rows_before_snapshot(client, app, monkeypatch):
    future = candles(HOLDOUT_START, count=60)
    with app.state.session_factory.begin() as session:
        session.add_all([MarketCandle(**candle.model_dump()) for candle in future])
    with app.state.session_factory() as session:
        rows = session.scalars(select(MarketCandle).order_by(MarketCandle.open_time)).all()
    monkeypatch.setattr("app.edge.api.candles_repository.list_candles", lambda *_, **__: rows)
    response = client.post("/api/edge-evaluations/run", json=request())
    assert response.status_code == 422
    assert "holdout" in response.json()["detail"]
    with app.state.session_factory() as session:
        record = session.scalar(select(EdgeExperiment))
        assert record.status == "error"
        assert record.candle_snapshot is None
        assert record.result is None


def test_phase4_backtest_route_cannot_evaluate_or_reveal_reserved_history(client, app):
    future = candles(HOLDOUT_START, count=12)
    with app.state.session_factory.begin() as session:
        session.add_all([MarketCandle(**candle.model_dump()) for candle in future])
    payload = {
        "strategy_id": "donchian_breakout",
        "strategy_parameters": {"lookback_period": 2},
        "interval": "1m",
        "limit": 50,
    }
    assert client.post("/api/backtests/run", json=payload).status_code == 422
    assert (
        client.post(
            "/api/backtests/run", json={**payload, "end": "2026-07-02T00:00:00Z"}
        ).status_code
        == 422
    )
    identifier = str(uuid4())
    with app.state.session_factory.begin() as session:
        session.add(
            BacktestRun(
                id=identifier,
                status="completed",
                strategy_id="donchian_breakout",
                strategy_code_version="audit",
                code_provenance="unavailable",
                run_config=payload,
                config_hash="audit",
                exchange="binance",
                symbol="BTCUSDT",
                interval="1m",
                dataset_end=HOLDOUT_START,
                metrics={"net_return": "1"},
            )
        )
    assert all(
        item["backtest_id"] != identifier for item in client.get("/api/backtests").json()["runs"]
    )
    for route in ("", "/candles", "/equity", "/trades"):
        assert client.get(f"/api/backtests/{identifier}{route}").status_code == 403


def test_archived_holdout_snapshot_is_inaccessible_but_development_replay_works(client, app):
    ids = (str(uuid4()), str(uuid4()))
    before = candles(datetime(2026, 6, 1, tzinfo=UTC), count=2)
    future = candles(HOLDOUT_START, count=2)
    with app.state.session_factory.begin() as session:
        for identifier, series in zip(ids, (before, future), strict=True):
            session.add(
                EdgeExperiment(
                    id=identifier,
                    status="completed",
                    strategy_id="donchian_breakout",
                    config=request(),
                    config_hash="audit",
                    dataset_hash="audit",
                    candle_snapshot=[item.model_dump(mode="json") for item in series],
                    result={"audit": "saved"},
                    code_version="audit",
                    code_provenance="unavailable",
                    oos_end=series[-1].close_time,
                )
            )
    assert len(client.get(f"/api/edge-evaluations/{ids[0]}/candles").json()["candles"]) == 2
    assert client.get(f"/api/edge-evaluations/{ids[1]}/candles").status_code == 403
    assert client.get(f"/api/edge-evaluations/{ids[1]}").status_code == 403
    listed = client.get("/api/edge-evaluations").json()["experiments"]
    assert ids[0] in {item["experiment_id"] for item in listed}
    assert ids[1] not in {item["experiment_id"] for item in listed}


def heavy_config() -> EdgeConfig:
    payload = request("1h")
    payload["backtest"]["limit"] = 30_000
    payload["training_candles"] = 4_000
    payload["testing_candles"] = 520
    payload["parameter_candidates"] = [
        {"lookback_period": lookback} for lookback in (497, 498, 499, 500)
    ]
    payload["cost_scenarios"] = [
        {
            "name": f"stress{index}",
            "commission_rate": "0.002",
            "spread_bps": "5",
            "slippage_bps": "10",
        }
        for index in range(3)
    ]
    return EdgeConfig.model_validate(payload)


def test_reported_heavy_profile_is_admitted_only_below_combined_work_budget():
    config = heavy_config()
    assert (30_000 - 4_000) // 520 == 50
    assert estimated_work(config, 30_000) > MAX_RESEARCH_WORK_UNITS
    with pytest.raises(ValueError, match="work budget exceeded"):
        check_research_budget(config, 30_000)
    modest = EdgeConfig.model_validate(request("1h"))
    assert check_research_budget(modest, 60) < MAX_RESEARCH_WORK_UNITS


def _slow_worker(_path, _config, _candles):
    time.sleep(30)


def test_worker_timeout_really_terminates_child_and_releases_process():
    before = {process.pid for process in multiprocessing.active_children()}
    with pytest.raises(TimeoutError, match="exceeded"):
        run_with_timeout(
            EdgeConfig.model_validate(request()),
            [],
            timeout_seconds=0.4,
            worker_fn=_slow_worker,
        )
    assert {process.pid for process in multiprocessing.active_children()} == before


def test_api_timeout_persists_error_and_releases_slot(client, app, monkeypatch):
    with app.state.session_factory() as session:
        for candle in candles(datetime(2026, 6, 1, tzinfo=UTC)):
            CandleRepository().upsert(session, candle)

    def timed_out(config, selected):
        return run_with_timeout(config, selected, timeout_seconds=0.4, worker_fn=_slow_worker)

    monkeypatch.setattr("app.edge.api.run_with_timeout", timed_out)
    response = client.post("/api/edge-evaluations/run", json=request())
    assert response.status_code == 504
    with app.state.session_factory() as session:
        record = session.scalar(select(EdgeExperiment))
        assert record.status == "error"
        assert "exceeded" in record.error
        assert record.completed_at is not None
        assert len(record.candle_snapshot) == 60
    from app.edge.api import slot

    assert slot.acquire(blocking=False)
    slot.release()


def test_postgres_summary_query_excludes_large_json_columns():
    url = os.getenv("QUANTBOT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("migrated disposable PostgreSQL required")
    app = create_app(Settings(database_url=url, log_level="ERROR"))
    identifier = str(uuid4())
    record = EdgeExperiment(
        id=identifier,
        status="completed",
        strategy_id="donchian_breakout",
        config=request(),
        config_hash="audit",
        dataset_hash="audit",
        oos_end=datetime(2024, 1, 1, tzinfo=UTC),
        candle_snapshot=[
            {
                "open_time": "2024-01-01T00:00:00Z",
                "close_time": "2024-01-01T00:00:59Z",
                "close": str(index),
            }
            for index in range(30_000)
        ],
        result={"large": "x" * 1_000_000},
        code_version="audit",
        code_provenance="unavailable",
    )
    statements = []

    def record_query(_connection, _cursor, statement, _parameters, _context, _many):
        if "FROM edge_experiments" in statement:
            statements.append(statement)

    try:
        with app.state.session_factory.begin() as session:
            session.add(record)
        event.listen(app.state.engine, "before_cursor_execute", record_query)
        with TestClient(app) as client:
            response = client.get("/api/edge-evaluations?limit=1")
        assert response.status_code == 200
        items = response.json()["experiments"]
        assert len(items) == 1 and items[0]["experiment_id"] == identifier
        assert items[0]["snapshot_available"] is True
        assert items[0]["result"] is None
        assert statements
        selection = statements[-1].split("FROM edge_experiments")[0]
        assert "edge_experiments.candle_snapshot IS NOT NULL" in selection
        assert "edge_experiments.candle_snapshot," not in selection
        assert "edge_experiments.result" not in selection
    finally:
        event.remove(app.state.engine, "before_cursor_execute", record_query)
        with app.state.session_factory.begin() as session:
            stored = session.get(EdgeExperiment, identifier)
            if stored is not None:
                session.delete(stored)
        app.state.engine.dispose()
