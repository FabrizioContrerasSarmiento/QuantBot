"""One temporal policy for exploratory research, separate from live market access."""

from datetime import UTC, datetime, timedelta
from typing import Protocol

HISTORICAL_INTERVALS = frozenset({"1h", "4h"})
HOLDOUT_START = datetime(2026, 7, 1, tzinfo=UTC)
EDGE_HISTORY_LIMIT = 30_000
LAST_DEVELOPMENT_CLOSE = HOLDOUT_START - timedelta(microseconds=1)


class TimedCandle(Protocol):
    open_time: datetime
    close_time: datetime


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("research candle timestamps must include a timezone")
    return value.astimezone(UTC)


def check_research_period(start: datetime | None, end: datetime | None) -> None:
    """Reject an explicit exploratory request for any part of the holdout."""
    if start is not None and _utc(start) >= HOLDOUT_START:
        raise ValueError("research holdout cannot be requested")
    if end is not None and _utc(end) > HOLDOUT_START:
        raise ValueError("research holdout cannot be requested")


def check_research_candles(candles: list[TimedCandle] | tuple[TimedCandle, ...]) -> None:
    """Check actual supplied bars, including a close exactly at the boundary."""
    for candle in candles:
        if _utc(candle.open_time) >= HOLDOUT_START or _utc(candle.close_time) >= HOLDOUT_START:
            raise ValueError("research holdout candle cannot be used")


def check_research_snapshot(snapshot: list[dict[str, object]] | None) -> None:
    """Protect stored snapshots even when their original experiment predates this policy."""
    if snapshot is None:
        return
    for candle in snapshot:
        for key in ("open_time", "close_time"):
            raw = candle.get(key)
            if not isinstance(raw, str):
                raise ValueError("research snapshot timestamp is unavailable")
            if _utc(datetime.fromisoformat(raw)) >= HOLDOUT_START:
                raise ValueError("research holdout snapshot cannot be accessed")
