"""Guard the resource probe's synthetic source and preregistered calendar."""

import json
from datetime import UTC, datetime, timedelta
from itertools import islice
from pathlib import Path

from scripts.second_campaign_probe import LAST_OPEN_EXCLUSIVE, ORIGIN, synthetic_candles


def test_synthetic_profile_is_deterministic_and_stays_before_holdout():
    for interval in ("1h", "4h"):
        step = timedelta(hours=int(interval[:-1]))
        for pattern in ("trend", "active"):
            first = list(islice(synthetic_candles(interval, pattern), 200))
            assert first == list(islice(synthetic_candles(interval, pattern), 200))
            assert first[0]["open_time"] == ORIGIN
            assert first[-1]["close_time"] == ORIGIN + 200 * step - timedelta(microseconds=1)
            assert all(row["low"] <= row["open"] <= row["high"] for row in first)
            assert all(row["exchange"] == "synthetic_" + pattern for row in first)
    assert LAST_OPEN_EXCLUSIVE == datetime(2026, 6, 1, tzinfo=UTC)


def test_validation_configs_include_last_microsecond_close_and_24_windows():
    path = Path(__file__).resolve().parents[2] / "docs/research/second_campaign_configs.json"
    entries = json.loads(path.read_text())["experiments"]
    assert len(entries) == 8
    for entry in entries:
        if entry["stage"] != "validation":
            continue
        config = entry["config"]
        backtest = config["backtest"]
        start = datetime.fromisoformat(backtest["start"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(backtest["end"].replace("Z", "+00:00"))
        step = timedelta(hours=int(backtest["interval"][:-1]))
        assert start + backtest["limit"] * step - timedelta(microseconds=1) == end
        assert (backtest["limit"] - config["training_candles"]) // config["testing_candles"] == 24
