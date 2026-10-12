"""Walk-forward analysis using the unchanged Phase 4 execution engine."""

import json
from decimal import Decimal, localcontext
from hashlib import sha256
from statistics import median

from app.backtesting.engine import BacktestEngine
from app.backtesting.schemas import (
    BacktestConfig,
    EquityPoint,
    PerformanceMetrics,
    SimulatedFill,
    SimulatedOrder,
)
from app.edge.schemas import EdgeConfig
from app.market_data.schemas import CandleData
from app.strategies.registry import registry
from app.strategies.schemas import SignalAction


def canonical_hash(value: object) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _metrics(metrics: PerformanceMetrics, fills: list[SimulatedFill]) -> dict[str, object]:
    values = metrics.model_dump(mode="json")
    closed = [
        fill.realized_pnl
        for fill in fills
        if fill.action is SignalAction.SELL and fill.realized_pnl is not None
    ]
    values["net_expectancy_per_closed_trade"] = (
        str(sum(closed, Decimal(0)) / len(closed)) if closed else None
    )
    return values


def _prior_regime(training: list[CandleData]) -> str:
    """Classify the preceding 48 bars, before the first test candle exists."""
    sample = training[-48:]
    changes = [
        abs(sample[index].close / sample[index - 1].close - 1) for index in range(1, len(sample))
    ]
    path = sum(changes, Decimal(0))
    if path / len(changes) > Decimal("0.003"):
        return "volatile"
    drift = abs(sample[-1].close / sample[0].close - 1)
    return "trending" if path and drift / path >= Decimal("0.45") else "sideways"


def _aggregate(
    windows: list[dict[str, object]],
    selected: list[tuple[PerformanceMetrics, list[SimulatedFill], list[EquityPoint]]],
    initial_capital: Decimal,
) -> dict[str, object]:
    factor = Decimal(1)
    benchmark = Decimal(1)
    peak = initial_capital
    max_drawdown = Decimal(0)
    all_closed: list[Decimal] = []
    seen: set[str] = set()
    execution_count = 0
    for metrics, fills, equity in selected:
        for fill in fills:
            if fill.order_id in seen:
                raise ValueError("duplicate out-of-sample fill")
            seen.add(fill.order_id)
            execution_count += 1
            if fill.action is SignalAction.SELL and fill.realized_pnl is not None:
                all_closed.append(fill.realized_pnl)
        base_factor = factor
        for point in equity:
            value = initial_capital * base_factor * point.equity / initial_capital
            peak = max(peak, value)
            max_drawdown = max(max_drawdown, (peak - value) / peak)
        factor *= Decimal(1) + metrics.net_return
        benchmark *= Decimal(1) + metrics.buy_hold_return
    gains = sum((value for value in all_closed if value > 0), Decimal(0))
    losses = sum((value for value in all_closed if value < 0), Decimal(0))
    regime_results: dict[str, dict[str, object]] = {}
    for regime in ("trending", "sideways", "volatile"):
        subset = [row for row in windows if row["prior_regime"] == regime]
        compounded = Decimal(1)
        for row in subset:
            compounded *= Decimal(1) + Decimal(str(row["testing"]["net_return"]))
        regime_results[regime] = {
            "window_count": len(subset),
            "compounded_net_return": str(compounded - 1) if subset else None,
        }
    returns = sorted(Decimal(str(row["testing"]["net_return"])) for row in windows)
    trade_count_buckets: dict[str, dict[str, object]] = {}
    for name, minimum, maximum in (("zero", 0, 0), ("one_to_four", 1, 4), ("five_plus", 5, None)):
        subset = [
            row
            for row in windows
            if minimum <= row["testing"]["closed_trade_count"]
            and (maximum is None or row["testing"]["closed_trade_count"] <= maximum)
        ]
        trade_count_buckets[name] = {
            "window_count": len(subset),
            "median_net_return": (
                str(median(Decimal(str(row["testing"]["net_return"])) for row in subset))
                if subset
                else None
            ),
        }
    return {
        "net_return": str(factor - 1),
        "max_drawdown": str(max_drawdown),
        "buy_hold_return": str(benchmark - 1),
        "closed_trade_count": len(all_closed),
        "execution_count": execution_count,
        "win_rate": str(sum(value > 0 for value in all_closed) / Decimal(len(all_closed)))
        if all_closed
        else None,
        "profit_factor": str(gains / abs(losses)) if losses else None,
        "net_expectancy_per_closed_trade": str(sum(all_closed, Decimal(0)) / len(all_closed))
        if all_closed
        else None,
        "regimes": regime_results,
        "trade_count_buckets": trade_count_buckets,
        "median_window_net_return": str(median(returns)),
        "worst_window_net_return": str(returns[0]),
        "positive_window_fraction": str(
            sum(value > 0 for value in returns) / Decimal(len(returns))
        ),
        "window_count": len(windows),
    }


class EdgeRunner:
    def __init__(self, engine: BacktestEngine | None = None) -> None:
        self.engine = engine or BacktestEngine()

    def run(
        self, config: EdgeConfig, candles: list[CandleData], *, previous_attempts: int = 0
    ) -> dict[str, object]:
        with localcontext() as context:
            context.prec = 80
            return self._run(config, candles, previous_attempts)

    def _run(
        self, config: EdgeConfig, candles: list[CandleData], previous_attempts: int
    ) -> dict[str, object]:
        backtest = config.backtest
        history = self.engine._validate_history(candles, backtest.interval)
        run_identity = canonical_hash(
            {
                "dataset": self.engine._dataset_hash(history),
                "config": config.model_dump(mode="json"),
            }
        )
        if len(history) < config.training_candles + config.testing_candles:
            raise ValueError("insufficient closed candles for one complete walk-forward window")
        window_count = (len(history) - config.training_candles) // config.testing_candles
        if window_count > 50:
            raise ValueError("at most 50 walk-forward windows are allowed")
        strategies = [
            registry.create(backtest.strategy_id, item) for item in config.parameter_candidates
        ]
        parameters = [strategy.config_values for strategy in strategies]
        if len({canonical_hash(item) for item in parameters}) != len(parameters):
            raise ValueError("parameter candidates must be distinct")
        if any(config.training_candles < strategy.minimum_history + 1 for strategy in strategies):
            raise ValueError("training window is shorter than strategy warm-up")
        scenario_configs = [("base", backtest)] + [
            (
                scenario.name,
                BacktestConfig.model_validate(
                    {
                        **backtest.model_dump(),
                        "commission_rate": scenario.commission_rate,
                        "spread_bps": scenario.spread_bps,
                        "slippage_bps": scenario.slippage_bps,
                    }
                ),
            )
            for scenario in config.cost_scenarios
        ]
        windows: list[dict[str, object]] = []
        selected: list[tuple[PerformanceMetrics, list[SimulatedFill], list[EquityPoint]]] = []
        cost_results: dict[str, list[str]] = {name: [] for name, _ in scenario_configs}
        parameter_results: dict[str, list[str]] = {canonical_hash(item): [] for item in parameters}
        for start in range(
            0,
            len(history) - config.training_candles - config.testing_candles + 1,
            config.testing_candles,
        ):
            train_end = start + config.training_candles
            test_end = train_end + config.testing_candles
            training = history[start:train_end]
            fold = history[start:test_end]
            training_runs = [
                self.engine.run(
                    strategy,
                    BacktestConfig.model_validate(
                        {**backtest.model_dump(), "strategy_parameters": strategy.config_values}
                    ),
                    training,
                )
                for strategy in strategies
            ]
            # Risk-adjusted training-only score. OOS scores never enter this decision.
            chosen = max(
                range(len(strategies)),
                key=lambda index: (
                    training_runs[index].metrics.net_return
                    - training_runs[index].metrics.max_drawdown,
                    -index,
                ),
            )
            test_runs: list[
                tuple[
                    PerformanceMetrics,
                    list[SimulatedOrder],
                    list[SimulatedFill],
                    list[EquityPoint],
                ]
            ] = []
            for index, strategy in enumerate(strategies):
                run = self.engine._simulate(
                    strategy,
                    backtest,
                    fold,
                    config.training_candles,
                    f"{run_identity}:{start}:{index}:base",
                    "testing",
                )
                test_runs.append(run)
                parameter_results[canonical_hash(parameters[index])].append(str(run[0].net_return))
            test_metrics, orders, fills, equity = test_runs[chosen]
            selected.append((test_metrics, fills, equity))
            cost_results["base"].append(str(test_metrics.net_return))
            for name, scenario_config in scenario_configs[1:]:
                stressed = self.engine._simulate(
                    strategies[chosen],
                    scenario_config,
                    fold,
                    config.training_candles,
                    f"{run_identity}:{start}:{chosen}:{name}",
                    "testing",
                )
                cost_results[name].append(str(stressed[0].net_return))
            windows.append(
                {
                    "index": len(windows),
                    "training_start": training[0].open_time.isoformat(),
                    "training_end": training[-1].close_time.isoformat(),
                    "testing_start": history[train_end].open_time.isoformat(),
                    "testing_end": history[test_end - 1].close_time.isoformat(),
                    "training_indices": [start, train_end],
                    "testing_indices": [train_end, test_end],
                    "prior_regime": _prior_regime(training),
                    "selected_parameters": parameters[chosen],
                    "training": _metrics(
                        training_runs[chosen].metrics, training_runs[chosen].fills
                    ),
                    "testing": _metrics(test_metrics, fills),
                    "candidate_training_scores": [
                        str(run.metrics.net_return - run.metrics.max_drawdown)
                        for run in training_runs
                    ],
                    "orders": [order.model_dump(mode="json") for order in orders],
                    "fills": [fill.model_dump(mode="json") for fill in fills],
                    "equity": [point.model_dump(mode="json") for point in equity],
                }
            )
        aggregate = _aggregate(windows, selected, backtest.initial_capital)
        scenario_returns = {name: str(_compound(values)) for name, values in cost_results.items()}
        sensitivity = {
            canonical_hash(item): {
                "parameters": item,
                "compounded_oos_return": str(_compound(parameter_results[canonical_hash(item)])),
            }
            for item in parameters
        }
        warnings: list[str] = []
        if aggregate["closed_trade_count"] < 30:
            warnings.append("small_sample_fewer_than_30_closed_trades")
        if any(row["testing"]["open_position"] for row in windows):
            warnings.append(
                "open_positions_marked_to_market_at_window_boundary_no_liquidation_cost"
            )
        if len(windows) < 3:
            warnings.append("fewer_than_3_out_of_sample_windows")
        if any(Decimal(value) < 0 for value in scenario_returns.values()):
            warnings.append("negative_return_in_cost_scenario")
        if len({Decimal(str(row["testing"]["net_return"])) > 0 for row in windows}) > 1:
            warnings.append("mixed_positive_and_nonpositive_window_returns")
        if previous_attempts:
            warnings.append("repeated_experiment_on_same_dataset_selection_bias")
        if len(parameters) > 1:
            warnings.append("multiple_parameter_candidates_selection_bias")
        if any(not value["window_count"] for value in aggregate["regimes"].values()):
            warnings.append("some_prior_regimes_unobserved")
        unused = len(history) - (windows[-1]["testing_indices"][1])
        return {
            "dataset_hash": self.engine._dataset_hash(history),
            "candle_count": len(history),
            "unused_tail_candles": unused,
            "selection_rule": (
                "max(training_net_return - training_max_drawdown), tie: first candidate"
            ),
            "position_boundary_rule": (
                "flat restart per fold; open holdings marked to market, no forced liquidation"
            ),
            "regime_rule": (
                "prior 48 training candles only; mean absolute return > 0.003 volatile, "
                "drift/path >= 0.45 trending, else sideways"
            ),
            "buy_hold_rule": (
                "same test windows, entry at first test open with configured spread/slippage "
                "and commission; mark to market at window end"
            ),
            "windows": windows,
            "aggregate": aggregate,
            "cost_scenarios": scenario_returns,
            "parameter_sensitivity": list(sensitivity.values()),
            "previous_attempts": previous_attempts,
            "warnings": warnings,
        }


def _compound(values: list[str]) -> Decimal:
    factor = Decimal(1)
    for value in values:
        factor *= Decimal(1) + Decimal(value)
    return factor - 1
