"""Experimental RSI mean-reversion hypothesis."""

from datetime import datetime

from app.market_data.schemas import CandleData
from app.strategies.base import Strategy
from app.strategies.indicators import rsi
from app.strategies.schemas import RsiMeanReversionConfig, Signal, SignalAction


class RsiMeanReversion(Strategy):
    strategy_id = "rsi_mean_reversion"
    name = "RSI Mean Reversion"
    description = "Experimental hypothesis; profitability has not been demonstrated."
    rules = "BUY when RSI exits oversold; SELL when RSI exits overbought."
    config_type = RsiMeanReversionConfig

    def __init__(self, config: RsiMeanReversionConfig) -> None:
        super().__init__(config)
        self.config: RsiMeanReversionConfig = config

    @property
    def minimum_history(self) -> int:
        return self.config.rsi_period + 2

    def evaluate(self, candles: list[CandleData], evaluated_at: datetime) -> list[Signal]:
        values = rsi([candle.close for candle in candles], self.config.rsi_period)
        signals: list[Signal] = []
        for index, candle in enumerate(candles):
            action = SignalAction.HOLD
            reason = "warm_up"
            previous = values[index - 1] if index > 0 else None
            current = values[index]
            if previous is not None and current is not None:
                if previous <= self.config.oversold and current > self.config.oversold:
                    action = SignalAction.BUY
                    reason = "rsi_crossed_above_oversold"
                elif previous >= self.config.overbought and current < self.config.overbought:
                    action = SignalAction.SELL
                    reason = "rsi_crossed_below_overbought"
                else:
                    reason = "no_threshold_exit"
            signals.append(
                self.signal(
                    candle,
                    evaluated_at,
                    action,
                    {
                        "reason": reason,
                        "rsi": current,
                        "hypothesis": "experimental_not_proven_profitable",
                    },
                )
            )
        return signals
