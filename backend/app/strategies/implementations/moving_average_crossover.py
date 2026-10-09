"""Moving-average crossover strategy."""

from datetime import datetime

from app.market_data.schemas import CandleData
from app.strategies.base import Strategy
from app.strategies.indicators import ema, sma
from app.strategies.schemas import MovingAverageConfig, Signal, SignalAction


class MovingAverageCrossover(Strategy):
    strategy_id = "moving_average_crossover"
    name = "Moving Average Crossover"
    description = "Signals only transitions between a fast and slow moving average."
    rules = "BUY on an upward crossover; SELL on a downward crossover."
    config_type = MovingAverageConfig

    def __init__(self, config: MovingAverageConfig) -> None:
        super().__init__(config)
        self.config: MovingAverageConfig = config

    @property
    def minimum_history(self) -> int:
        return self.config.slow_period + 1

    def evaluate(self, candles: list[CandleData], evaluated_at: datetime) -> list[Signal]:
        closes = [candle.close for candle in candles]
        indicator = sma if self.config.ma_type == "SMA" else ema
        fast = indicator(closes, self.config.fast_period)
        slow = indicator(closes, self.config.slow_period)
        signals: list[Signal] = []
        for index, candle in enumerate(candles):
            action = SignalAction.HOLD
            reason = "warm_up"
            required = (fast[index - 1], slow[index - 1], fast[index], slow[index])
            if index > 0 and None not in required:
                previous_fast = fast[index - 1]
                previous_slow = slow[index - 1]
                current_fast = fast[index]
                current_slow = slow[index]
                if previous_fast <= previous_slow and current_fast > current_slow:
                    action = SignalAction.BUY
                    reason = "fast_ma_crossed_above_slow_ma"
                elif previous_fast >= previous_slow and current_fast < current_slow:
                    action = SignalAction.SELL
                    reason = "fast_ma_crossed_below_slow_ma"
                else:
                    reason = "no_crossover"
            signals.append(
                self.signal(
                    candle,
                    evaluated_at,
                    action,
                    {
                        "reason": reason,
                        "fast_ma": fast[index],
                        "slow_ma": slow[index],
                        "ma_type": self.config.ma_type,
                    },
                )
            )
        return signals
