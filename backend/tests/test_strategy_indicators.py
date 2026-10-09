from decimal import Decimal

import pytest

from app.strategies.indicators import atr, ema, rsi, sma


def decimals(*values: str) -> list[Decimal]:
    return [Decimal(value) for value in values]


def test_sma_known_values_and_warm_up() -> None:
    assert sma(decimals("1", "2", "3", "4"), 3) == [
        None,
        None,
        Decimal("2"),
        Decimal("3"),
    ]


def test_ema_uses_sma_seed_then_recursive_smoothing() -> None:
    assert ema(decimals("1", "2", "3", "4"), 3) == [
        None,
        None,
        Decimal("2"),
        Decimal("3"),
    ]


def test_rsi_uses_wilder_smoothing() -> None:
    values = rsi(decimals("1", "2", "3", "2", "3"), 3)

    assert values[:3] == [None, None, None]
    assert values[3] == Decimal("66.66666666666666666666666667")
    assert values[4] == Decimal("77.77777777777777777777777778")


def test_rsi_flat_series_is_neutral() -> None:
    assert rsi(decimals("5", "5", "5"), 2) == [None, None, Decimal("50")]


def test_atr_known_values_and_warm_up() -> None:
    values = atr(
        decimals("10", "12", "13"),
        decimals("8", "9", "11"),
        decimals("9", "11", "12"),
        2,
    )

    assert values == [None, Decimal("2.5"), Decimal("2.25")]


@pytest.mark.parametrize("indicator", [sma, ema, rsi])
def test_price_indicators_reject_invalid_period(indicator) -> None:
    with pytest.raises(ValueError, match="positive integer"):
        indicator(decimals("1", "2"), 0)


def test_short_series_returns_only_warm_up_values() -> None:
    source = decimals("1", "2")

    assert sma(source, 3) == [None, None]
    assert ema(source, 3) == [None, None]
    assert rsi(source, 3) == [None, None]
    assert source == decimals("1", "2")


def test_atr_validates_shapes_and_prices() -> None:
    with pytest.raises(ValueError, match="equal lengths"):
        atr(decimals("2"), decimals("1"), [], 1)
    with pytest.raises(ValueError, match="high cannot"):
        atr(decimals("1"), decimals("2"), decimals("1.5"), 1)
