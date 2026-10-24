"""Symbol isolation for historical imports; no strategy evaluations."""

import io
import os
import zipfile
from dataclasses import replace
from hashlib import sha256

import httpx
import pytest
from sqlalchemy import func, select

from app.config import Settings
from app.db.models import HistoricalCandleImport, MarketCandle
from app.db.session import build_session_factory
from app.market_data.history_import import (
    fetch_month_archive,
    import_month_archive,
    parse_month_archive,
)
from app.market_data.repository import CandleRepository
from tests.test_historical_research import monthly_zip


def eth_source():
    btc, _ = monthly_zip(interval="4h")
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(btc)) as old, zipfile.ZipFile(out, "w") as new:
        new.writestr("ETHUSDT-4h-2024-01.csv", old.read(old.namelist()[0]))
    data = out.getvalue()
    return data, f"{sha256(data).hexdigest()}  ETHUSDT-4h-2024-01.zip"


def eth_archive():
    data, checksum = eth_source()
    return parse_month_archive(
        data, interval="4h", month="2024-01", symbol="ETHUSDT", checksum_text=checksum
    )


def test_fetch_symbol_and_reject_wrong_file():
    data, checksum = eth_source()
    urls = []

    def respond(request):
        urls.append(str(request.url))
        return (
            httpx.Response(200, text=checksum)
            if str(request.url).endswith(".CHECKSUM")
            else httpx.Response(200, content=data)
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        archive = fetch_month_archive(client, interval="4h", month="2024-01", symbol="ETHUSDT")
        assert all("/ETHUSDT/4h/ETHUSDT-" in url for url in urls)
        assert {c.symbol for c in archive.candles} == {"ETHUSDT"}
        with pytest.raises(ValueError, match="symbol"):
            fetch_month_archive(client, interval="4h", month="2024-01", symbol="OTHER")
    for symbol, digest in [("BTCUSDT", checksum), ("BTCUSDT", None)]:
        with pytest.raises(ValueError, match="SHA-256|named Binance CSV"):
            parse_month_archive(
                data, interval="4h", month="2024-01", symbol=symbol, checksum_text=digest
            )


def assert_isolation(factory, monkeypatch):
    btc, checksum = monthly_zip(interval="4h")
    btc_archive = parse_month_archive(btc, interval="4h", month="2024-01", checksum_text=checksum)
    eth = eth_archive()
    locks = []
    original = CandleRepository.lock_market

    def record(session, exchange, symbol, interval):
        locks.append((exchange, symbol, interval))
        original(session, exchange, symbol, interval)

    monkeypatch.setattr(CandleRepository, "lock_market", staticmethod(record))
    assert import_month_archive(factory, btc_archive)["inserted"] == 186
    assert import_month_archive(factory, eth)["inserted"] == 186
    assert import_month_archive(factory, eth)["inserted"] == 0
    assert {x[1] for x in locks} == {"BTCUSDT", "ETHUSDT"}
    with factory() as session:
        for symbol in ("BTCUSDT", "ETHUSDT"):
            rows = CandleRepository().list_candles(
                session, exchange="binance", symbol=symbol, interval="4h", limit=200
            )
            assert len(rows) == 186 and {r.symbol for r in rows} == {symbol}
        row = session.scalar(select(MarketCandle).where(MarketCandle.symbol == "ETHUSDT"))
        row.close += 1
        session.commit()
    with pytest.raises(ValueError, match="conflicting"):
        import_month_archive(factory, eth)
    assert import_month_archive(factory, btc_archive)["inserted"] == 0
    for malformed in (
        replace(eth, symbol="BTCUSDT"),
        replace(eth, source_url=btc_archive.source_url),
        replace(eth, candles=btc_archive.candles),
    ):
        with pytest.raises(ValueError, match="symbol/market"):
            import_month_archive(factory, malformed)
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(MarketCandle)) == 372
        manifest = session.scalar(
            select(HistoricalCandleImport).where(HistoricalCandleImport.symbol == "ETHUSDT")
        )
        manifest.symbol = "BTCUSDT"
        session.commit()
    with pytest.raises(ValueError, match="stored manifest"):
        import_month_archive(factory, eth)


def test_symbol_isolation_conflicts_and_manifest(app, monkeypatch):
    assert_isolation(app.state.session_factory, monkeypatch)


def test_postgres_symbol_isolation(monkeypatch):
    url = os.getenv("ETH_IMPORT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("disposable migrated PostgreSQL required")
    engine, factory = build_session_factory(Settings(database_url=url))
    try:
        assert_isolation(factory, monkeypatch)
    finally:
        engine.dispose()


def test_postgres_market_lock_is_symbol_specific():
    import time

    from sqlalchemy.exc import OperationalError

    url = os.getenv("ETH_IMPORT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("disposable migrated PostgreSQL required")
    engine, factory = build_session_factory(Settings(database_url=url))
    try:
        with factory() as first, factory() as second:
            CandleRepository.lock_market(first, "binance", "BTCUSDT", "4h")
            CandleRepository.lock_market(second, "binance", "ETHUSDT", "4h")
            second.rollback()
            started = time.monotonic()
            with pytest.raises(OperationalError, match="lock timeout"):
                CandleRepository.lock_market(second, "binance", "BTCUSDT", "4h")
            assert 4 <= time.monotonic() - started < 8
            second.rollback()
            first.rollback()
            CandleRepository.lock_market(second, "binance", "BTCUSDT", "4h")
    finally:
        engine.dispose()
