"""Bounded inputs for reproducible walk-forward experiments."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.backtesting.schemas import BacktestConfig
from app.edge.identity import canonicalize_decimals
from app.research_policy import (
    EDGE_HISTORY_LIMIT,
    HISTORICAL_INTERVALS,
    check_research_period,
)
from app.strategies.registry import registry


class CostScenario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=40)
    commission_rate: Decimal = Field(ge=0, le=Decimal("0.1"))
    spread_bps: Decimal = Field(ge=0, le=1000)
    slippage_bps: Decimal = Field(ge=0, le=1000)


class ResearchBacktestConfig(BacktestConfig):
    """Research-only history bounds; the Phase 4 backtest contract stays at 5,000."""

    interval: Literal["1m", "5m", "1h", "4h"] = "1m"
    limit: int = Field(default=1000, ge=3, le=EDGE_HISTORY_LIMIT)

    @model_validator(mode="after")
    def protect_historical_holdout(self) -> "ResearchBacktestConfig":
        if self.interval not in HISTORICAL_INTERVALS and self.limit > 5000:
            raise ValueError("1m/5m research retains the 5,000-candle limit")
        if self.interval in HISTORICAL_INTERVALS and self.end is None:
            raise ValueError("1h/4h research requires end at or before 2026-07-01T00:00:00Z")
        check_research_period(self.start, self.end)
        return self


class EdgeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    backtest: ResearchBacktestConfig
    parameter_candidates: list[dict[str, object]] = Field(min_length=1, max_length=4)
    training_candles: int = Field(ge=20, le=4000)
    testing_candles: int = Field(ge=3, le=2000)
    cost_scenarios: list[CostScenario] = Field(min_length=1, max_length=3)

    @field_validator("backtest", mode="before")
    @classmethod
    def accept_existing_backtest_configs(cls, backtest: object) -> object:
        if isinstance(backtest, BacktestConfig) and not isinstance(
            backtest, ResearchBacktestConfig
        ):
            return ResearchBacktestConfig.model_validate(backtest.model_dump())
        return backtest

    @field_validator("backtest")
    @classmethod
    def normalize_backtest(cls, backtest: ResearchBacktestConfig) -> ResearchBacktestConfig:
        return canonicalize_decimals(backtest)

    @field_validator("parameter_candidates")
    @classmethod
    def resolve_candidates(
        cls, candidates: list[dict[str, object]], info
    ) -> list[dict[str, object]]:
        backtest: BacktestConfig | None = info.data.get("backtest")
        if backtest is None:
            # Let Pydantic report the missing or invalid backtest field.
            return candidates
        try:
            resolved = [
                canonicalize_decimals(
                    registry.create(backtest.strategy_id, candidate).config
                ).model_dump(mode="json")
                for candidate in candidates
            ]
        except KeyError as error:
            raise ValueError("unknown strategy") from error
        return resolved

    @field_validator("cost_scenarios")
    @classmethod
    def normalize_scenarios(cls, scenarios: list[CostScenario]) -> list[CostScenario]:
        return canonicalize_decimals(scenarios)

    @model_validator(mode="after")
    def validate_experiment(self) -> "EdgeConfig":
        if self.backtest.split_mode != "full":
            raise ValueError("walk-forward manages its own splits; split_mode must be full")
        if self.backtest.strategy_parameters:
            raise ValueError("use parameter_candidates; backtest.strategy_parameters must be empty")
        if self.training_candles + self.testing_candles > self.backtest.limit:
            raise ValueError("training and testing candles exceed the dataset limit")
        names = [scenario.name for scenario in self.cost_scenarios]
        if len(names) != len(set(names)) or "base" in names:
            raise ValueError("cost scenario names must be unique and cannot be 'base'")
        return self
