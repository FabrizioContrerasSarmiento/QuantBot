"""Causal strategy evaluation over normalized closed candles."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.market_data.schemas import SUPPORTED_INTERVALS, CandleData
from app.strategies.base import Strategy
from app.strategies.repository import SignalRepository
from app.strategies.schemas import EvaluationResult, SignalAction


class StrategyEngine:
    """Normalize history, report discontinuities and persist actionable signals."""

    def __init__(self, signal_repository: SignalRepository | None = None) -> None:
        self.signal_repository = signal_repository or SignalRepository()

    def evaluate(
        self,
        strategy: Strategy,
        candles: list[CandleData],
        *,
        session: Session | None = None,
        evaluated_at: datetime | None = None,
        before_persist: Callable[[], None] | None = None,
    ) -> EvaluationResult:
        closed = [candle for candle in candles if candle.is_closed]
        closed.sort(key=lambda candle: candle.open_time)
        keys = [
            (candle.exchange, candle.symbol, candle.interval, candle.open_time) for candle in closed
        ]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate candles are not allowed")
        if closed:
            market = (closed[0].exchange, closed[0].symbol, closed[0].interval)
            if any(
                (candle.exchange, candle.symbol, candle.interval) != market for candle in closed
            ):
                raise ValueError("all candles must belong to one market and interval")
        now = evaluated_at or datetime.now(tz=UTC)
        signals = strategy.evaluate(closed, now)
        actionable = [signal for signal in signals if signal.action is not SignalAction.HOLD]
        persisted = 0
        if session is not None:
            if before_persist is not None:
                before_persist()
            persisted = self.signal_repository.persist_evaluation(session, signals)
        return EvaluationResult(
            strategy_id=strategy.strategy_id,
            config_hash=strategy.config_hash,
            evaluated_candles=len(closed),
            gaps=self._find_gaps(closed),
            signals=actionable,
            latest_signal=signals[-1] if signals else None,
            persisted_signals=persisted,
        )

    @staticmethod
    def _find_gaps(candles: list[CandleData]) -> list[dict[str, object]]:
        if len(candles) < 2:
            return []
        interval_ms = SUPPORTED_INTERVALS[candles[0].interval]
        expected = timedelta(milliseconds=interval_ms)
        gaps: list[dict[str, object]] = []
        for previous, current in zip(candles, candles[1:]):
            actual = current.open_time - previous.open_time
            if actual != expected:
                gaps.append(
                    {
                        "after": previous.open_time,
                        "before": current.open_time,
                        "expected_seconds": int(expected.total_seconds()),
                        "actual_seconds": int(actual.total_seconds()),
                        "missing_candles": max(int(actual / expected) - 1, 0),
                    }
                )
        return gaps
