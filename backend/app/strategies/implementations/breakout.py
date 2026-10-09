"""Donchian close breakout using only earlier confirmed candles."""

from datetime import datetime

from app.market_data.schemas import CandleData
from app.strategies.base import Strategy
from app.strategies.schemas import DonchianBreakoutConfig, Signal, SignalAction


class DonchianBreakout(Strategy):
    strategy_id = "donchian_breakout"
    name = "Donchian Breakout"
    description = "Compares close with prior confirmed highs and lows."
    rules = "BUY above the prior channel; SELL below it; current candle is excluded."
    config_type = DonchianBreakoutConfig

    def __init__(self, config: DonchianBreakoutConfig) -> None:
        super().__init__(config)
        self.config: DonchianBreakoutConfig = config

    @property
    def minimum_history(self) -> int:
        return self.config.lookback_period + 1

    def evaluate(self, candles: list[CandleData], evaluated_at: datetime) -> list[Signal]:
        signals: list[Signal] = []
        lookback = self.config.lookback_period
        for index, candle in enumerate(candles):
            action = SignalAction.HOLD
            reason = "warm_up"
            upper = None
            lower = None
            if index >= lookback:
                previous = candles[index - lookback : index]
                upper = max(item.high for item in previous)
                lower = min(item.low for item in previous)
                if candle.close > upper:
                    action = SignalAction.BUY
                    reason = "close_above_prior_channel"
                elif candle.close < lower:
                    action = SignalAction.SELL
                    reason = "close_below_prior_channel"
                else:
                    reason = "close_inside_prior_channel"
            signals.append(
                self.signal(
                    candle,
                    evaluated_at,
                    action,
                    {"reason": reason, "channel_high": upper, "channel_low": lower},
                )
            )
        return signals
