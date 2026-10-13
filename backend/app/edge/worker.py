"""Run one bounded edge evaluation in a disposable process.

The parent owns database writes. The child writes to a private temporary file
so transferring a large result cannot block its termination on timeout.
"""

import multiprocessing
import pickle
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from app.edge.budget import RESEARCH_TIMEOUT_SECONDS
from app.edge.runner import EdgeRunner
from app.edge.schemas import EdgeConfig
from app.market_data.schemas import CandleData


def _compute(path: str, config: EdgeConfig, candles: list[CandleData]) -> None:
    try:
        outcome = ("ok", EdgeRunner().run(config, candles))
    except Exception as error:
        outcome = ("error", type(error).__name__, str(error))
    with open(path, "xb") as stream:
        pickle.dump(outcome, stream, protocol=pickle.HIGHEST_PROTOCOL)


def run_with_timeout(
    config: EdgeConfig,
    candles: list[CandleData],
    *,
    timeout_seconds: float = RESEARCH_TIMEOUT_SECONDS,
    worker_fn: Callable[[str, EdgeConfig, list[CandleData]], None] = _compute,
) -> dict[str, object]:
    """Return a complete result or terminate the child before raising TimeoutError."""
    context = multiprocessing.get_context("spawn")
    with tempfile.TemporaryDirectory(prefix="quantbot-edge-") as directory:
        path = str(Path(directory) / "result.pickle")
        process = context.Process(target=worker_fn, args=(path, config, candles), daemon=True)
        started = False
        try:
            deadline = time.monotonic() + timeout_seconds
            process.start()
            started = True
            process.join(timeout=max(0, deadline - time.monotonic()))
            if process.is_alive():
                raise TimeoutError(f"edge evaluation exceeded {timeout_seconds:g}s")
            if process.exitcode != 0 or not Path(path).is_file():
                raise RuntimeError("edge worker exited without a complete result")
            with open(path, "rb") as stream:
                outcome = pickle.load(stream)
            if outcome[0] == "ok":
                return outcome[1]
            if outcome[1] in {"ValueError", "ArithmeticError"}:
                raise ValueError(outcome[2])
            raise RuntimeError(f"edge worker {outcome[1]}: {outcome[2]}")
        finally:
            if started:
                if process.is_alive():
                    process.terminate()
                process.join(timeout=1)
                if process.is_alive():
                    process.kill()
                    process.join(timeout=1)
                process.close()
