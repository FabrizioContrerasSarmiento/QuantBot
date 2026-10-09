from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.market_data.schemas import CandleData, utc_from_milliseconds
from tests.market_fixtures import candle


def test_timestamp_conversion_is_utc() -> None:
    timestamp = utc_from_milliseconds(1_704_067_200_000)

    assert timestamp == datetime(2024, 1, 1, tzinfo=UTC)


def test_decimal_precision_is_preserved() -> None:
    value = candle()

    assert value.close == Decimal("101.1234567890")


def test_invalid_ohlcv_is_rejected() -> None:
    payload = candle().model_dump()
    payload["high"] = Decimal("99")
    with pytest.raises(ValidationError, match="high must be at least"):
        CandleData(**payload)


def test_open_candle_remains_open() -> None:
    value = candle(closed=False)

    assert value.is_closed is False
