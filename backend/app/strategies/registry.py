"""Registry for discoverable strategy implementations."""

from app.strategies.base import Strategy
from app.strategies.implementations.breakout import DonchianBreakout
from app.strategies.implementations.moving_average_crossover import MovingAverageCrossover
from app.strategies.implementations.rsi_mean_reversion import RsiMeanReversion
from app.strategies.schemas import StrategyConfig


class StrategyRegistry:
    """Build validated strategies without coupling callers to implementations."""

    def __init__(self) -> None:
        self._strategies: dict[str, type[Strategy]] = {
            strategy.strategy_id: strategy
            for strategy in (MovingAverageCrossover, RsiMeanReversion, DonchianBreakout)
        }

    def list(self) -> list[dict[str, object]]:
        return [self.describe(strategy_id) for strategy_id in self._strategies]

    def describe(self, strategy_id: str) -> dict[str, object]:
        strategy_type = self._strategies.get(strategy_id)
        if strategy_type is None:
            raise KeyError(strategy_id)
        defaults = strategy_type.config_type()
        return {
            "strategy_id": strategy_type.strategy_id,
            "name": strategy_type.name,
            "description": strategy_type.description,
            "rules": strategy_type.rules,
            "parameters": strategy_type.config_type.model_json_schema(),
            "defaults": defaults.model_dump(mode="json"),
        }

    def create(self, strategy_id: str, parameters: dict[str, object] | None = None) -> Strategy:
        strategy_type = self._strategies.get(strategy_id)
        if strategy_type is None:
            raise KeyError(strategy_id)
        config: StrategyConfig = strategy_type.config_type.model_validate(parameters or {})
        return strategy_type(config)


registry = StrategyRegistry()
