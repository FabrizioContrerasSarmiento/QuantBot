"""Bounded inputs for reproducible walk-forward experiments."""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.backtesting.schemas import BacktestConfig


class CostScenario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=40)
    commission_rate: Decimal = Field(ge=0, le=Decimal("0.1"))
    spread_bps: Decimal = Field(ge=0, le=1000)
    slippage_bps: Decimal = Field(ge=0, le=1000)


class EdgeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    backtest: BacktestConfig
    parameter_candidates: list[dict[str, object]] = Field(min_length=1, max_length=4)
    training_candles: int = Field(ge=20, le=4000)
    testing_candles: int = Field(ge=3, le=2000)
    cost_scenarios: list[CostScenario] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def validate_experiment(self) -> "EdgeConfig":
        if self.backtest.split_mode != "full":
            raise ValueError("walk-forward manages its own splits; split_mode must be full")
        if self.training_candles + self.testing_candles > self.backtest.limit:
            raise ValueError("training and testing candles exceed the dataset limit")
        names = [scenario.name for scenario in self.cost_scenarios]
        if len(names) != len(set(names)) or "base" in names:
            raise ValueError("cost scenario names must be unique and cannot be 'base'")
        return self
