"""Measure preregistered edge profiles using synthetic candles only.

Run inside a memory-limited container against a disposable, migrated database.
No historical archive is read by this script.
"""

import argparse
import hashlib
import json
import os
import random
import threading
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, insert, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import MarketCandle
from app.edge.schemas import EdgeConfig
from app.main import create_app

ORIGIN = datetime(2023, 1, 1, tzinfo=UTC)
LAST_OPEN_EXCLUSIVE = datetime(2026, 6, 1, tzinfo=UTC)
SEED = 62002
PATTERNS = ("trend", "active")


def synthetic_candles(interval: str, pattern: str):
    """Yield a repeatable price path with either low or frequent trading activity."""
    if interval not in {"1h", "4h"} or pattern not in PATTERNS:
        raise ValueError("unsupported synthetic profile")
    step = timedelta(hours=int(interval[:-1]))
    count = (LAST_OPEN_EXCLUSIVE - ORIGIN) // step
    rng = random.Random(SEED + int(interval[:-1]) + (1 if pattern == "active" else 0))
    for index in range(count):
        opened_at = ORIGIN + index * step
        if pattern == "active":
            phase = index % 96
            level = min(phase, 96 - phase) * 100
        else:
            level = index * 2 + (index % 96)
        close = Decimal(50000 + level + rng.randint(-2, 2))
        yield {
            "exchange": "synthetic_" + pattern,
            "symbol": "BTCUSDT",
            "interval": interval,
            "open_time": opened_at,
            "close_time": opened_at + step - timedelta(microseconds=1),
            "open": close,
            "high": close + 50,
            "low": close - 50,
            "close": close,
            "volume": Decimal(10),
            "is_closed": True,
        }


def prepare(database_url: str) -> None:
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            for pattern in PATTERNS:
                for interval in ("1h", "4h"):
                    exchange = "synthetic_" + pattern
                    current = session.scalar(
                        select(func.count())
                        .select_from(MarketCandle)
                        .where(MarketCandle.exchange == exchange, MarketCandle.interval == interval)
                    )
                    expected = (LAST_OPEN_EXCLUSIVE - ORIGIN) // timedelta(hours=int(interval[:-1]))
                    if current == expected:
                        continue
                    if current:
                        raise RuntimeError(f"partial synthetic dataset: {exchange} {interval}")
                    batch = []
                    for candle in synthetic_candles(interval, pattern):
                        batch.append(candle)
                        if len(batch) == 1000:
                            session.execute(insert(MarketCandle), batch)
                            batch.clear()
                    if batch:
                        session.execute(insert(MarketCandle), batch)
                    session.commit()
                    print(
                        json.dumps(
                            {"prepared": exchange, "interval": interval, "candles": expected}
                        ),
                        flush=True,
                    )
    finally:
        engine.dispose()


def _memory_bytes() -> int:
    return int(Path("/sys/fs/cgroup/memory.current").read_text())


def run_profile(
    database_url: str, config_path: Path, index: int, pattern: str, repeats: int
) -> None:
    if pattern not in PATTERNS:
        raise ValueError("unsupported synthetic profile")
    entry = json.loads(config_path.read_text())["experiments"][index]
    config = EdgeConfig.model_validate(entry["config"])
    payload = config.model_dump(mode="json")
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if digest != entry["config_hash"]:
        raise ValueError("configuration hash mismatch")
    settings = Settings(
        database_url=database_url,
        market_exchange="synthetic_" + pattern,
        live_trading_enabled=False,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        for repeat in range(repeats):
            stop = threading.Event()
            samples = []

            def sample_memory():
                while not stop.wait(0.05):
                    samples.append(_memory_bytes())

            baseline = _memory_bytes()
            monitor = threading.Thread(target=sample_memory, daemon=True)
            monitor.start()
            started = time.monotonic()
            try:
                response = client.post("/api/edge-evaluations/run", json=payload, timeout=125)
            finally:
                elapsed = time.monotonic() - started
                stop.set()
                monitor.join(timeout=1)
            record = {
                "profile_index": index,
                "stage": entry["stage"],
                "interval": entry["interval"],
                "strategy_id": entry["strategy_id"],
                "pattern": pattern,
                "seed": SEED,
                "repeat": repeat + 1,
                "config_hash": digest,
                "estimated_work_units": entry["estimated_work_units"],
                "http_status": response.status_code,
                "seconds": round(elapsed, 3),
                "cgroup_baseline_mib": round(baseline / 1048576, 2),
                "cgroup_peak_mib": round(max([baseline, *samples]) / 1048576, 2),
                "response_bytes": len(response.content),
                "cgroup_max_bytes": Path("/sys/fs/cgroup/memory.max").read_text().strip(),
            }
            print(json.dumps(record, sort_keys=True), flush=True)
            if response.status_code != 200:
                raise RuntimeError(f"synthetic profile failed HTTP {response.status_code}")
    app.state.engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument(
        "--config-path", type=Path, default=Path("/campaign/second_campaign_configs.json")
    )
    parser.add_argument("--index", type=int, choices=range(8))
    parser.add_argument("--pattern", choices=PATTERNS)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    database_url = os.environ["DATABASE_URL"]
    if args.action == "prepare":
        prepare(database_url)
    else:
        if args.index is None or args.pattern is None or args.repeats < 1:
            parser.error("run requires --index, --pattern and positive --repeats")
        run_profile(database_url, args.config_path, args.index, args.pattern, args.repeats)


if __name__ == "__main__":
    main()
