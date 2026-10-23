"""Guard the resource probe's synthetic source and preregistered calendar."""

import json
from datetime import UTC, datetime, timedelta
from itertools import islice
from pathlib import Path

from app.edge.budget import estimated_work
from app.edge.runner import canonical_hash
from app.edge.schemas import EdgeConfig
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


def test_only_one_hour_development_changes_for_official_march_gap():
    path = Path(__file__).resolve().parents[2] / "docs/research/second_campaign_configs.json"
    entries = json.loads(path.read_text())["experiments"]
    prior_six_hashes = (
        "d1c06fccf4e78684c988fd11dd40a2b9b1b5f70ed2cd864f5dab872a7c86a426",
        "a6300662c24dfb5a68df141e818256c80c2845ccbceadbfb3d4f655341c1f52b",
        "21cb8cd26a3f4863afab5d28359d8c19a824ec1916eaeb6bd09d1019690a7e8e",
        "8774d571bbd7556d6de017e0206d17f65984e987187d5ea8f364c33ecf04043e",
        "8bf57f972fd2439984265ee3fd483a74eafe0a06c97a507dc61cc54007b72b71",
        "68901c78b84d26c1aa314a40b672dd2ce6e49561d0f57501051320f05383b10c",
    )
    assert tuple(entry["config_hash"] for entry in entries[2:]) == prior_six_hashes
    for index, entry in enumerate(entries):
        config = EdgeConfig.model_validate(entry["config"])
        backtest = config.backtest
        assert entry["config_hash"] == canonical_hash(config.model_dump(mode="json"))
        assert entry["estimated_work_units"] == estimated_work(config, backtest.limit)
        if index < 2:
            assert entry["stage"] == "development"
            assert backtest.interval == "1h"
            assert backtest.start == datetime(2023, 4, 1, tzinfo=UTC)
            assert backtest.limit == 15_384
            assert (backtest.limit - config.training_candles) // config.testing_candles == 25
        elif entry["stage"] == "development":
            assert backtest.start == datetime(2023, 1, 1, tzinfo=UTC)
