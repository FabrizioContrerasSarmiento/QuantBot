"""Bounded, idempotent imports of Binance Spot monthly 1h/4h archives."""

import argparse
import calendar
import csv
import hashlib
import io
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
from sqlalchemy import insert, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db.models import HistoricalCandleImport, MarketCandle, StrategySignal
from app.db.session import build_session_factory
from app.market_data.repository import CandleRepository
from app.market_data.schemas import SUPPORTED_INTERVALS, CandleData
from app.research_policy import HISTORICAL_INTERVALS, HOLDOUT_START, check_research_candles

BASE_URL = "https://data.binance.vision/data/spot/monthly/klines"
IMPORT_SYMBOLS = frozenset({"BTCUSDT", "ETHUSDT"})
MONTH_PATTERN = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")
CHECKSUM_PATTERN = re.compile(r"^([0-9a-fA-F]{64})\s+\*?([^\s]+)$")


@dataclass(frozen=True)
class MonthlyArchive:
    source_url: str
    checksum_url: str | None
    archive_sha256: str
    checksum_verified: bool
    interval: str
    month: str
    candles: tuple[CandleData, ...]
    symbol: str = "BTCUSDT"


def _symbol(value: str) -> str:
    if value not in IMPORT_SYMBOLS:
        raise ValueError("historical symbol must be BTCUSDT or ETHUSDT")
    return value


def _source(symbol: str, interval: str, month: str) -> str:
    return f"{BASE_URL}/{symbol}/{interval}/{symbol}-{interval}-{month}.zip"


def _month_dates(month: str) -> tuple[datetime, datetime]:
    if not MONTH_PATTERN.fullmatch(month):
        raise ValueError("month must be YYYY-MM")
    year, number = (int(item) for item in month.split("-"))
    first = datetime(year, number, 1, tzinfo=UTC)
    last = first + timedelta(days=calendar.monthrange(year, number)[1])
    return first, last


def _timestamp(raw: str) -> tuple[datetime, str]:
    value = int(raw)
    if 1_000_000_000_000 <= value < 10_000_000_000_000:
        unit, label = 1000, "milliseconds"
    elif 1_000_000_000_000_000 <= value < 10_000_000_000_000_000:
        unit, label = 1_000_000, "microseconds"
    else:
        raise ValueError("Binance timestamp must use milliseconds or microseconds")
    seconds, remainder = divmod(value, unit)
    return datetime.fromtimestamp(seconds, tz=UTC) + timedelta(
        microseconds=remainder * (1_000_000 // unit)
    ), label


def parse_month_archive(
    archive_bytes: bytes,
    *,
    interval: str,
    month: str,
    checksum_text: str | None,
    symbol: str = "BTCUSDT",
) -> MonthlyArchive:
    """Verify archive provenance and every expected closed candle before any write."""
    symbol = _symbol(symbol)
    if interval not in HISTORICAL_INTERVALS:
        raise ValueError("only 1h and 4h monthly Spot archives are supported")
    first, next_month = _month_dates(month)
    if next_month > HOLDOUT_START:
        raise ValueError("holdout month cannot be imported for exploratory research")
    if len(archive_bytes) > 20_000_000:
        raise ValueError("monthly archive exceeds the import size limit")
    name = f"{symbol}-{interval}-{month}.zip"
    source_url = _source(symbol, interval, month)
    digest = hashlib.sha256(archive_bytes).hexdigest()
    if checksum_text is not None:
        match = CHECKSUM_PATTERN.fullmatch(checksum_text.strip())
        if match is None or match.group(2) != name or match.group(1).lower() != digest:
            raise ValueError("Binance archive SHA-256 does not match its checksum")
    try:
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            members = archive.infolist()
            if len(members) != 1 or members[0].filename != name[:-4] + ".csv":
                raise ValueError("archive must contain exactly its named Binance CSV")
            if members[0].file_size > 10_000_000:
                raise ValueError("monthly CSV exceeds the import size limit")
            with archive.open(members[0]) as stream:
                reader = csv.reader(io.TextIOWrapper(stream, encoding="utf-8"))
                candles: list[CandleData] = []
                timestamp_unit: str | None = None
                step = timedelta(milliseconds=SUPPORTED_INTERVALS[interval])
                for row in reader:
                    if len(row) != 12:
                        raise ValueError("Binance CSV row must contain 12 columns")
                    opened_at, open_unit = _timestamp(row[0])
                    closed_at, close_unit = _timestamp(row[6])
                    if open_unit != close_unit or (
                        timestamp_unit is not None and open_unit != timestamp_unit
                    ):
                        raise ValueError("mixed Binance timestamp units")
                    timestamp_unit = open_unit
                    expected_open = first + len(candles) * step
                    if opened_at != expected_open:
                        raise ValueError("duplicate, out-of-order or missing historical candle")
                    terminal_tick = timedelta(
                        microseconds=1 if open_unit == "microseconds" else 1000
                    )
                    if closed_at != opened_at + step - terminal_tick:
                        raise ValueError("historical candle has a malformed close time")
                    candles.append(
                        CandleData(
                            exchange="binance",
                            symbol=symbol,
                            interval=interval,
                            open_time=opened_at,
                            close_time=closed_at,
                            open=Decimal(row[1]),
                            high=Decimal(row[2]),
                            low=Decimal(row[3]),
                            close=Decimal(row[4]),
                            volume=Decimal(row[5]),
                            is_closed=True,
                        )
                    )
    except (zipfile.BadZipFile, EOFError, UnicodeError) as error:
        raise ValueError("invalid Binance monthly ZIP/CSV") from error
    expected_count = int((next_month - first) / step)
    if len(candles) != expected_count:
        raise ValueError("historical month is incomplete")
    return MonthlyArchive(
        source_url=source_url,
        checksum_url=source_url + ".CHECKSUM" if checksum_text is not None else None,
        archive_sha256=digest,
        checksum_verified=checksum_text is not None,
        interval=interval,
        month=month,
        candles=tuple(candles),
        symbol=symbol,
    )


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def import_month_archive(
    session_factory: sessionmaker[Session], archive: MonthlyArchive
) -> dict[str, object]:
    """Insert only absent rows; reject all differences atomically under the market lock."""
    candles = archive.candles
    if not candles:
        raise ValueError("monthly archive has no candles")
    symbol = _symbol(archive.symbol)
    source = _source(symbol, archive.interval, archive.month)
    if archive.source_url != source or archive.checksum_url != (
        source + ".CHECKSUM" if archive.checksum_verified else None
    ):
        raise ValueError("archive source does not match its symbol/market")
    if any(
        (candle.exchange, candle.symbol, candle.interval) != ("binance", symbol, archive.interval)
        for candle in candles
    ):
        raise ValueError("archive candles do not match its symbol/market")
    check_research_candles(candles)
    with session_factory.begin() as session:
        CandleRepository.lock_market(session, "binance", symbol, archive.interval)
        prior = session.scalar(
            select(HistoricalCandleImport).where(
                HistoricalCandleImport.source_url == archive.source_url
            )
        )
        if prior is not None and (prior.exchange, prior.symbol, prior.interval, prior.month) != (
            "binance",
            symbol,
            archive.interval,
            archive.month,
        ):
            raise ValueError("stored manifest does not match its symbol/market")
        if prior is not None and prior.archive_sha256 != archive.archive_sha256:
            raise ValueError("source archive changed since its previous import")
        existing = {
            _utc(row.open_time): row
            for row in session.scalars(
                select(MarketCandle).where(
                    MarketCandle.exchange == "binance",
                    MarketCandle.symbol == symbol,
                    MarketCandle.interval == archive.interval,
                    MarketCandle.open_time >= candles[0].open_time,
                    MarketCandle.open_time <= candles[-1].open_time,
                )
            )
        }
        missing = []
        for candle in candles:
            row = existing.get(candle.open_time)
            if row is None:
                missing.append(candle.model_dump())
            elif (
                _utc(row.close_time) != candle.close_time
                or not row.is_closed
                or any(
                    getattr(row, field) != getattr(candle, field)
                    for field in ("open", "high", "low", "close", "volume")
                )
            ):
                raise ValueError(f"conflicting existing candle at {candle.open_time.isoformat()}")
        if missing:
            active_signal = session.scalar(
                select(StrategySignal.id)
                .where(
                    StrategySignal.exchange == "binance",
                    StrategySignal.symbol == symbol,
                    StrategySignal.interval == archive.interval,
                    StrategySignal.candle_open_time >= missing[0]["open_time"],
                    StrategySignal.is_active.is_(True),
                )
                .limit(1)
            )
            if active_signal is not None:
                raise ValueError(
                    "historical backfill may invalidate active signals; review required"
                )
            session.execute(insert(MarketCandle), missing)
        if prior is None:
            session.add(
                HistoricalCandleImport(
                    source_url=archive.source_url,
                    checksum_url=archive.checksum_url,
                    archive_sha256=archive.archive_sha256,
                    checksum_verified=archive.checksum_verified,
                    exchange="binance",
                    symbol=symbol,
                    interval=archive.interval,
                    month=archive.month,
                    candle_count=len(candles),
                    first_open=candles[0].open_time,
                    last_close=candles[-1].close_time,
                )
            )
        elif archive.checksum_verified and not prior.checksum_verified:
            prior.checksum_verified = True
            prior.checksum_url = archive.checksum_url
    return {
        "source_url": archive.source_url,
        "archive_sha256": archive.archive_sha256,
        "checksum_verified": archive.checksum_verified,
        "candles": len(candles),
        "inserted": len(missing),
    }


def fetch_month_archive(
    client: httpx.Client, *, interval: str, month: str, symbol: str = "BTCUSDT"
) -> MonthlyArchive:
    """Download public Binance Vision data and its published checksum when present."""
    symbol = _symbol(symbol)
    first, next_month = _month_dates(month)
    if interval not in HISTORICAL_INTERVALS or first >= HOLDOUT_START or next_month > HOLDOUT_START:
        raise ValueError("month or interval is outside the research development dataset")
    url = _source(symbol, interval, month)
    checksum_response = client.get(url + ".CHECKSUM")
    if checksum_response.status_code == 404:
        checksum_text = None
    else:
        checksum_response.raise_for_status()
        checksum_text = checksum_response.text
    response = client.get(url)
    response.raise_for_status()
    return parse_month_archive(
        response.content, interval=interval, month=month, checksum_text=checksum_text, symbol=symbol
    )


def _months(start: str, end: str) -> list[str]:
    first, _ = _month_dates(start)
    last, _ = _month_dates(end)
    if first > last or last >= HOLDOUT_START:
        raise ValueError("invalid or holdout month range")
    months = []
    current = first
    while current <= last:
        months.append(current.strftime("%Y-%m"))
        current = (current.replace(day=28) + timedelta(days=4)).replace(day=1)
    return months


def main() -> None:
    parser = argparse.ArgumentParser(description="Import verified Binance Spot 1h/4h monthly data")
    parser.add_argument("--symbol", default="BTCUSDT", choices=sorted(IMPORT_SYMBOLS))
    parser.add_argument("--interval", required=True, choices=sorted(HISTORICAL_INTERVALS))
    parser.add_argument("--from-month", required=True)
    parser.add_argument("--through-month", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    months = _months(args.from_month, args.through_month)
    engine, factory = (None, None) if args.dry_run else build_session_factory(Settings())
    try:
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            for month in months:
                archive = fetch_month_archive(
                    client, interval=args.interval, month=month, symbol=args.symbol
                )
                result = (
                    {
                        "source_url": archive.source_url,
                        "archive_sha256": archive.archive_sha256,
                        "checksum_verified": archive.checksum_verified,
                        "candles": len(archive.candles),
                        "inserted": 0,
                    }
                    if factory is None
                    else import_month_archive(factory, archive)
                )
                print(json.dumps(result, sort_keys=True), flush=True)
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    main()
