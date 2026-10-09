from datetime import UTC, datetime

from app.market_data.providers.binance import BinanceSpotProvider


def test_binance_rest_row_is_normalized_without_network() -> None:
    row = [
        1_704_067_200_000,
        "42000.1234567890",
        "42100.1234567890",
        "41900.1234567890",
        "42050.1234567890",
        "10.1234567890",
        1_704_067_259_999,
    ]

    candle = BinanceSpotProvider()._from_rest_row(
        row,
        "BTCUSDT",
        "1m",
        datetime(2024, 1, 1, 0, 2, tzinfo=UTC),
    )

    assert candle.symbol == "BTCUSDT"
    assert str(candle.close) == "42050.1234567890"
    assert candle.is_closed is True
