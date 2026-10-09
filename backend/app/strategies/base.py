"""Strategy abstraction and shared deterministic signal construction."""

import json
from abc import ABC, abstractmethod
from datetime import datetime
from hashlib import sha256

from app.market_data.schemas import CandleData
from app.strategies.schemas import Signal, SignalAction, StrategyConfig


def canonical_config(config: StrategyConfig) -> tuple[dict[str, object], str]:
    """Return canonical JSON-compatible parameters and their stable SHA-256 hash."""

    values = config.model_dump(mode="json")
    encoded = json.dumps(values, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return values, sha256(encoded.encode("utf-8")).hexdigest()


class Strategy(ABC):
    """Provider-independent strategy interface."""

    strategy_id: str
    name: str
    description: str
    rules: str
    config_type: type[StrategyConfig]

    def __init__(self, config: StrategyConfig) -> None:
        self.config = config
        self.config_values, self.config_hash = canonical_config(config)

    @property
    @abstractmethod
    def minimum_history(self) -> int:
        """Return candles required before a decision can be produced."""

    @abstractmethod
    def evaluate(self, candles: list[CandleData], evaluated_at: datetime) -> list[Signal]:
        """Evaluate chronological closed candles without future data."""

    def signal(
        self,
        candle: CandleData,
        evaluated_at: datetime,
        action: SignalAction,
        metadata: dict[str, object],
    ) -> Signal:
        return Signal(
            strategy_id=self.strategy_id,
            strategy_name=self.name,
            strategy_config=self.config_values,
            config_hash=self.config_hash,
            exchange=candle.exchange,
            symbol=candle.symbol,
            interval=candle.interval,
            candle_open_time=candle.open_time,
            evaluated_at=evaluated_at,
            action=action,
            metadata={"close": candle.close, **metadata},
        )
