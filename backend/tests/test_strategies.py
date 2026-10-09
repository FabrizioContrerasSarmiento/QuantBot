from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.market_data.schemas import CandleData
from app.strategies.engine import StrategyEngine
from app.strategies.registry import registry
from app.strategies.schemas import SignalAction

EVALUATED_AT = datetime(2026, 2, 1, tzinfo=UTC)


def candles(
    closes: list[int], *, closed: bool = True, start_minute: int = 0
) -> list[CandleData]:
    result = []
    for offset, close in enumerate(closes):
        open_time = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(
            minutes=start_minute + offset
        )
        price = Decimal(close)
        result.append(
            CandleData(
                exchange="binance",
                symbol="BTCUSDT",
                interval="1m",
                open_time=open_time,
                close_time=open_time + timedelta(seconds=59),
                open=price,
                high=price + 1,
                low=price - 1,
                close=price,
                volume=Decimal(10),
                is_closed=closed,
            )
        )
    return result


def actions(strategy_id: str, prices: list[int], parameters: dict[str, object]):
    strategy = registry.create(strategy_id, parameters)
    return strategy.evaluate(candles(prices), EVALUATED_AT)


def test_moving_average_requires_an_actual_crossover() -> None:
    signals = actions(
        "moving_average_crossover",
        [3, 2, 1, 2, 4, 5, 2],
        {"fast_period": 2, "slow_period": 3, "ma_type": "SMA"},
    )

    assert [signal.action for signal in signals] == [
        SignalAction.HOLD,
        SignalAction.HOLD,
        SignalAction.HOLD,
        SignalAction.HOLD,
        SignalAction.BUY,
        SignalAction.HOLD,
        SignalAction.SELL,
    ]


def test_rsi_signals_only_threshold_exits() -> None:
    signals = actions(
        "rsi_mean_reversion",
        [5, 4, 3, 4, 5, 4],
        {"rsi_period": 2, "oversold": 40, "overbought": 60},
    )

    actionable = [signal.action for signal in signals if signal.action is not SignalAction.HOLD]
    assert actionable == [SignalAction.BUY, SignalAction.SELL]


def test_donchian_excludes_current_candle_from_channel() -> None:
    signals = actions("donchian_breakout", [5, 6, 8, 3], {"lookback_period": 2})

    assert signals[-2].action is SignalAction.BUY
    assert signals[-2].metadata["channel_high"] == Decimal(7)
    assert signals[-1].action is SignalAction.SELL
    assert signals[-1].metadata["channel_low"] == Decimal(5)


def test_engine_sorts_history_ignores_open_candles_and_reports_gaps() -> None:
    history = candles([1, 2, 3])
    history[1] = history[1].model_copy(
        update={
            "open_time": history[1].open_time + timedelta(minutes=1),
            "close_time": history[1].close_time + timedelta(minutes=1),
        }
    )
    history[2] = history[2].model_copy(
        update={
            "open_time": history[2].open_time + timedelta(minutes=1),
            "close_time": history[2].close_time + timedelta(minutes=1),
        }
    )
    open_candle = candles([9], closed=False, start_minute=10)[0]
    strategy = registry.create("donchian_breakout", {"lookback_period": 2})

    result = StrategyEngine().evaluate(
        strategy, [open_candle, history[2], history[0], history[1]], evaluated_at=EVALUATED_AT
    )

    assert result.evaluated_candles == 3
    assert len(result.gaps) == 1
    assert result.gaps[0]["missing_candles"] == 1


def test_engine_rejects_duplicate_candles() -> None:
    item = candles([1])[0]
    strategy = registry.create("donchian_breakout", {"lookback_period": 2})

    with pytest.raises(ValueError, match="duplicate"):
        StrategyEngine().evaluate(strategy, [item, item], evaluated_at=EVALUATED_AT)


def test_strategy_evaluation_is_deterministic_and_has_no_lookahead() -> None:
    strategy = registry.create(
        "moving_average_crossover",
        {"fast_period": 2, "slow_period": 3, "ma_type": "EMA"},
    )
    history = candles([3, 2, 1, 2, 4, 1])
    prefix = strategy.evaluate(history[:5], EVALUATED_AT)
    complete = strategy.evaluate(history, EVALUATED_AT)

    assert prefix == complete[:5]
    assert complete == strategy.evaluate(history, EVALUATED_AT)


@pytest.mark.parametrize(
    ("strategy_id", "parameters"),
    [
        ("moving_average_crossover", {"fast_period": 3, "slow_period": 3}),
        ("rsi_mean_reversion", {"oversold": 80, "overbought": 20}),
        ("donchian_breakout", {"lookback_period": 0}),
    ],
)
def test_invalid_strategy_configs_are_rejected(
    strategy_id: str, parameters: dict[str, object]
) -> None:
    with pytest.raises(ValidationError):
        registry.create(strategy_id, parameters)
