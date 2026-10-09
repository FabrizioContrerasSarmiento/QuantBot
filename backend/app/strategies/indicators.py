"""Causal technical indicators using Decimal arithmetic.

Warm-up positions return ``None``. EMA starts with an SMA seed at ``period - 1``.
RSI uses Wilder smoothing after mean gains/losses from the first ``period`` changes.
ATR uses Wilder smoothing after the mean of the first ``period`` true ranges.
"""

from decimal import Decimal

IndicatorSeries = list[Decimal | None]


def _validate_period(period: int) -> None:
    if isinstance(period, bool) or period <= 0:
        raise ValueError("period must be a positive integer")


def sma(values: list[Decimal], period: int) -> IndicatorSeries:
    """Return a causal simple moving average with a ``period - 1`` warm-up."""

    _validate_period(period)
    result: IndicatorSeries = [None] * len(values)
    if len(values) < period:
        return result
    total = sum(values[:period], Decimal(0))
    result[period - 1] = total / Decimal(period)
    for index in range(period, len(values)):
        total += values[index] - values[index - period]
        result[index] = total / Decimal(period)
    return result


def ema(values: list[Decimal], period: int) -> IndicatorSeries:
    """Return an EMA seeded by the first ``period`` values' SMA."""

    _validate_period(period)
    result: IndicatorSeries = [None] * len(values)
    if len(values) < period:
        return result
    current = sum(values[:period], Decimal(0)) / Decimal(period)
    result[period - 1] = current
    multiplier = Decimal(2) / Decimal(period + 1)
    for index in range(period, len(values)):
        current = current + multiplier * (values[index] - current)
        result[index] = current
    return result


def rsi(values: list[Decimal], period: int) -> IndicatorSeries:
    """Return Wilder RSI; the first value appears after ``period`` price changes."""

    _validate_period(period)
    result: IndicatorSeries = [None] * len(values)
    if len(values) <= period:
        return result
    gains: list[Decimal] = []
    losses: list[Decimal] = []
    for index in range(1, period + 1):
        change = values[index] - values[index - 1]
        gains.append(max(change, Decimal(0)))
        losses.append(max(-change, Decimal(0)))
    average_gain = sum(gains, Decimal(0)) / Decimal(period)
    average_loss = sum(losses, Decimal(0)) / Decimal(period)
    result[period] = _rsi_value(average_gain, average_loss)
    for index in range(period + 1, len(values)):
        change = values[index] - values[index - 1]
        gain = max(change, Decimal(0))
        loss = max(-change, Decimal(0))
        average_gain = (average_gain * Decimal(period - 1) + gain) / Decimal(period)
        average_loss = (average_loss * Decimal(period - 1) + loss) / Decimal(period)
        result[index] = _rsi_value(average_gain, average_loss)
    return result


def _rsi_value(average_gain: Decimal, average_loss: Decimal) -> Decimal:
    if average_gain == 0 and average_loss == 0:
        return Decimal(50)
    if average_loss == 0:
        return Decimal(100)
    if average_gain == 0:
        return Decimal(0)
    relative_strength = average_gain / average_loss
    return Decimal(100) - Decimal(100) / (Decimal(1) + relative_strength)


def atr(
    highs: list[Decimal], lows: list[Decimal], closes: list[Decimal], period: int
) -> IndicatorSeries:
    """Return Wilder ATR seeded by the mean of the first ``period`` true ranges."""

    _validate_period(period)
    if not (len(highs) == len(lows) == len(closes)):
        raise ValueError("highs, lows and closes must have equal lengths")
    if any(high < low for high, low in zip(highs, lows, strict=True)):
        raise ValueError("high cannot be below low")
    result: IndicatorSeries = [None] * len(highs)
    if len(highs) < period:
        return result
    true_ranges = [highs[0] - lows[0]]
    for index in range(1, len(highs)):
        true_ranges.append(
            max(
                highs[index] - lows[index],
                abs(highs[index] - closes[index - 1]),
                abs(lows[index] - closes[index - 1]),
            )
        )
    current = sum(true_ranges[:period], Decimal(0)) / Decimal(period)
    result[period - 1] = current
    for index in range(period, len(true_ranges)):
        current = (current * Decimal(period - 1) + true_ranges[index]) / Decimal(period)
        result[index] = current
    return result
