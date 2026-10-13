"""Historical 1h/4h imports and research preserve the audited 1m/5m contracts."""

import csv
import gzip
import hashlib
import io
import json
import os
import resource
import time
import zipfile
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, inspect, select

from app.backtesting.schemas import BacktestConfig
from app.config import Settings
from app.db.models import HistoricalCandleImport, MarketCandle, StrategySignal
from app.edge.runner import EdgeRunner, canonical_hash
from app.edge.schemas import EdgeConfig
from app.main import create_app
from app.market_data.history_import import (
    _months,
    fetch_month_archive,
    import_month_archive,
    parse_month_archive,
)
from app.market_data.schemas import CandleData
from app.research_policy import EDGE_HISTORY_LIMIT, HOLDOUT_START

CAMPAIGN = Path(__file__).resolve().parents[2] / "docs/research/first_campaign_artifacts.json.gz"


def monthly_zip(interval="1h", month="2024-01", unit="ms", bad_row=None):
    first = datetime.fromisoformat(month + "-01T00:00:00+00:00")
    following = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    step = timedelta(hours=1 if interval == "1h" else 4)
    divisor = 1000 if unit == "ms" else 1_000_000
    rows = []
    count = int((following - first) / step)
    for index in range(count):
        when = first + index * step
        price = 100 if index % 12 < 6 else 110
        start = int(when.timestamp() * divisor)
        end = int((when + step).timestamp() * divisor) - 1
        rows.append(
            [
                start,
                str(price),
                str(price + 1),
                str(price - 1),
                str(price),
                "10.00000000",
                end,
                "0",
                "1",
                "0",
                "0",
                "0",
            ]
        )
    if bad_row is not None:
        bad_row(rows)
    output = io.StringIO()
    csv.writer(output, lineterminator="\n").writerows(rows)
    data = io.BytesIO()
    name = f"BTCUSDT-{interval}-{month}"
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        entry = zipfile.ZipInfo(name + ".csv", date_time=(2020, 1, 1, 0, 0, 0))
        entry.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(entry, output.getvalue())
    binary = data.getvalue()
    checksum = f"{hashlib.sha256(binary).hexdigest()}  {name}.zip\n"
    return binary, checksum


def parse(*, interval="1h", month="2024-01", unit="ms", bad_row=None, checksum=True):
    archive, digest = monthly_zip(interval, month, unit, bad_row)
    return parse_month_archive(
        archive, interval=interval, month=month, checksum_text=digest if checksum else None
    )


@pytest.mark.parametrize(
    "interval,unit,month,count",
    [
        ("1h", "ms", "2024-01", 744),
        ("4h", "ms", "2024-01", 186),
        ("1h", "us", "2025-02", 672),
        ("4h", "us", "2025-02", 168),
    ],
)
def test_import_parses_exact_month_and_timestamp_units(interval, unit, month, count):
    archive = parse(interval=interval, month=month, unit=unit)
    assert archive.checksum_verified is True
    assert len(archive.candles) == count
    assert archive.candles[0].open_time == datetime.fromisoformat(month + "-01T00:00:00+00:00")
    assert archive.candles[-1].is_closed is True


def test_import_rejects_checksum_gap_duplicate_and_malformed_time():
    binary, checksum = monthly_zip()
    with pytest.raises(ValueError, match="SHA-256"):
        parse_month_archive(
            binary,
            interval="1h",
            month="2024-01",
            checksum_text="0" * 64 + "  BTCUSDT-1h-2024-01.zip",
        )
    assert parse_month_archive(
        binary, interval="1h", month="2024-01", checksum_text=checksum
    ).checksum_verified
    for mutate in [
        lambda rows: rows[5].__setitem__(0, rows[4][0]),
        lambda rows: rows[5].__setitem__(0, rows[5][0] + 3_600_000),
        lambda rows: rows[5].__setitem__(6, rows[5][6] - 1),
    ]:
        with pytest.raises(ValueError, match="duplicate|malformed"):
            parse(bad_row=mutate)
    with pytest.raises(ValueError, match="incomplete"):
        parse(bad_row=lambda rows: rows.pop())


def test_import_is_idempotent_and_conflict_fails_without_rewrite(app):
    archive = parse()
    factory = app.state.session_factory
    first = import_month_archive(factory, archive)
    second = import_month_archive(factory, archive)
    assert (first["inserted"], second["inserted"]) == (744, 0)
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(MarketCandle)) == 744
        manifest = session.scalar(select(HistoricalCandleImport))
        assert manifest.archive_sha256 == archive.archive_sha256
        assert manifest.checksum_verified is True
        existing = session.scalar(select(MarketCandle).order_by(MarketCandle.open_time))
        existing.close = Decimal("101")
        session.commit()
    with pytest.raises(ValueError, match="conflicting existing candle"):
        import_month_archive(factory, archive)
    with factory() as session:
        assert session.scalar(select(MarketCandle).order_by(MarketCandle.open_time)).close == 101
        assert session.scalar(select(func.count()).select_from(MarketCandle)) == 744
        assert session.scalar(select(func.count()).select_from(HistoricalCandleImport)) == 1


def test_archive_without_checksum_records_unverified_source(app):
    archive = parse(interval="4h", checksum=False)
    result = import_month_archive(app.state.session_factory, archive)
    assert result["checksum_verified"] is False
    with app.state.session_factory() as session:
        stored = session.scalar(select(HistoricalCandleImport))
        assert stored.checksum_url is None
        assert stored.checksum_verified is False
    verified = parse(interval="4h")
    assert import_month_archive(app.state.session_factory, verified)["inserted"] == 0
    with app.state.session_factory() as session:
        assert session.scalar(select(HistoricalCandleImport)).checksum_verified is True


def test_historical_backfill_cannot_leave_later_signal_active(app):
    archive = parse()
    with app.state.session_factory.begin() as session:
        session.add(
            StrategySignal(
                strategy_id="donchian_breakout",
                strategy_name="Donchian",
                strategy_config={"lookback_period": 2},
                config_hash="historical-test",
                exchange="binance",
                symbol="BTCUSDT",
                interval="1h",
                candle_open_time=archive.candles[-1].open_time,
                evaluated_at=archive.candles[-1].close_time,
                action="BUY",
                is_active=True,
                signal_metadata={},
            )
        )
    with pytest.raises(ValueError, match="active signals"):
        import_month_archive(app.state.session_factory, archive)
    with app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(MarketCandle)) == 0
        assert session.scalar(select(func.count()).select_from(HistoricalCandleImport)) == 0


def test_fetch_checksums_and_holdout_are_enforced_without_network():
    binary, checksum = monthly_zip()
    requests = []

    def respond(request):
        requests.append(str(request.url))
        if str(request.url).endswith(".CHECKSUM"):
            return httpx.Response(200, text=checksum)
        return httpx.Response(200, content=binary)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        archive = fetch_month_archive(client, interval="1h", month="2024-01")
        assert archive.checksum_verified and len(requests) == 2
        with pytest.raises(ValueError, match="outside"):
            fetch_month_archive(client, interval="1h", month="2026-07")
    assert len(requests) == 2
    assert _months("2024-01", "2024-03") == ["2024-01", "2024-02", "2024-03"]
    with pytest.raises(ValueError, match="holdout"):
        _months("2026-06", "2026-07")


def request(interval, count):
    return {
        "backtest": {
            "strategy_id": "donchian_breakout",
            "symbol": "BTCUSDT",
            "interval": interval,
            "limit": count,
            "end": "2024-02-01T00:00:00Z",
            "initial_capital": "1000",
        },
        "parameter_candidates": [{"lookback_period": 2}],
        "training_candles": 40,
        "testing_candles": 20,
        "cost_scenarios": [
            {"name": "stress", "commission_rate": "0.002", "spread_bps": "5", "slippage_bps": "10"}
        ],
    }


@pytest.mark.parametrize("interval,count", [("1h", 744), ("4h", 186)])
def test_historical_api_round_trip_and_replay(client, app, interval, count):
    archive = parse(interval=interval)
    import_month_archive(app.state.session_factory, archive)
    response = client.post("/api/edge-evaluations/run", json=request(interval, count))
    assert response.status_code == 200, response.text
    experiment = response.json()
    assert experiment["dataset_hash"] == experiment["result"]["dataset_hash"]
    assert experiment["result"]["aggregate"]["window_count"] > 0
    snapshot = client.get(f"/api/edge-evaluations/{experiment['experiment_id']}/candles")
    assert snapshot.status_code == 200
    rows = snapshot.json()["candles"]
    assert len(rows) == count
    replay = EdgeRunner().run(
        EdgeConfig.model_validate(experiment["config"]),
        [CandleData.model_validate(row) for row in rows],
    )
    assert replay["windows"] == experiment["result"]["windows"]
    assert replay["aggregate"] == experiment["result"]["aggregate"]
    candles = client.get(f"/api/market/candles?symbol=BTCUSDT&interval={interval}&limit=2")
    assert candles.status_code == 200
    assert len(candles.json()["candles"]) == 2


def test_research_limit_is_separate_and_holdout_has_two_guards():
    with pytest.raises(ValueError):
        BacktestConfig(strategy_id="donchian_breakout", limit=5001)
    with pytest.raises(ValueError, match="1m/5m"):
        EdgeConfig.model_validate(request("1m", 5001))
    valid = request("1h", EDGE_HISTORY_LIMIT)
    assert EdgeConfig.model_validate(valid).backtest.limit == EDGE_HISTORY_LIMIT
    valid["backtest"]["limit"] = EDGE_HISTORY_LIMIT + 1
    with pytest.raises(ValueError):
        EdgeConfig.model_validate(valid)
    missing_end = request("1h", 100)
    del missing_end["backtest"]["end"]
    with pytest.raises(ValueError, match="requires end"):
        EdgeConfig.model_validate(missing_end)
    after = request("4h", 100)
    after["backtest"]["end"] = HOLDOUT_START.isoformat()
    candles = list(parse(interval="4h").candles[:100])
    changed = [
        candle.model_copy(
            update={
                "open_time": candle.open_time.replace(year=2026, month=7),
                "close_time": candle.close_time.replace(year=2026, month=7),
            }
        )
        for candle in candles
    ]
    with pytest.raises(ValueError, match="holdout"):
        EdgeRunner().run(EdgeConfig.model_validate(after), changed)
    after["backtest"]["end"] = "2026-07-02T00:00:00Z"
    with pytest.raises(ValueError, match="requires end"):
        EdgeConfig.model_validate(after)


@pytest.mark.parametrize("number", [1, 4])
def test_existing_1m_5m_campaign_identity_and_finances_unchanged(number):
    with gzip.open(CAMPAIGN, "rt") as stream:
        historical = json.load(stream)
    attempt = historical["attempts"][number - 1]
    config = EdgeConfig.model_validate(attempt["config"])
    assert config.model_dump(mode="json") == attempt["config"]
    assert canonical_hash(config.model_dump(mode="json")) == attempt["config_hash"]
    candles = [
        CandleData.model_validate(item) for item in historical["snapshots"][attempt["dataset_key"]]
    ]
    result = EdgeRunner().run(config, candles)
    assert result == attempt["result"]


def test_postgres_migrated_historical_import_and_old_tables_survive():
    url = os.getenv("QUANTBOT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("disposable migrated PostgreSQL URL required")
    app = create_app(Settings(database_url=url, log_level="ERROR"))
    try:
        tables = set(inspect(app.state.engine).get_table_names())
        assert {"market_candles", "edge_experiments", "historical_candle_imports"} <= tables
        archive = parse(interval="4h", month="2023-03", unit="us")
        first = import_month_archive(app.state.session_factory, archive)
        second = import_month_archive(app.state.session_factory, archive)
        assert first["inserted"] in (0, 186) and second["inserted"] == 0
        with app.state.session_factory() as session:
            stored = session.scalar(
                select(HistoricalCandleImport).where(
                    HistoricalCandleImport.source_url == archive.source_url
                )
            )
            assert stored.archive_sha256 == archive.archive_sha256
            assert stored.checksum_verified is True
    finally:
        app.state.engine.dispose()


@pytest.mark.skipif(
    os.getenv("QUANTBOT_RUN_PERFORMANCE_TESTS") != "1",
    reason="explicit opt-in for 30,000-candle resource test",
)
def test_thirty_thousand_hourly_candles_resource_budget():
    source = list(parse().candles)
    start = datetime(2022, 1, 1, tzinfo=UTC)
    sample = [
        source[index % len(source)].model_copy(
            update={
                "open_time": start + timedelta(hours=index),
                "close_time": start + timedelta(hours=index + 1, milliseconds=-1),
            }
        )
        for index in range(EDGE_HISTORY_LIMIT)
    ]
    payload = request("1h", EDGE_HISTORY_LIMIT)
    payload["backtest"]["end"] = "2026-07-01T00:00:00Z"
    payload["training_candles"] = 4000
    payload["testing_candles"] = 1000
    started = time.perf_counter()
    result = EdgeRunner().run(EdgeConfig.model_validate(payload), sample)
    elapsed = time.perf_counter() - started
    peak_mib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    assert result["candle_count"] == EDGE_HISTORY_LIMIT
    assert result["aggregate"]["window_count"] == 26
    assert elapsed < 60, (elapsed, peak_mib)
    assert peak_mib < 700, (elapsed, peak_mib)
    print(f"30k research run: {elapsed:.2f}s, process peak {peak_mib:.1f} MiB")
