"""Temporal boundary reserved for independent historical research validation."""

from datetime import UTC, datetime

HISTORICAL_INTERVALS = frozenset({"1h", "4h"})
HOLDOUT_START = datetime(2026, 7, 1, tzinfo=UTC)
EDGE_HISTORY_LIMIT = 30_000
