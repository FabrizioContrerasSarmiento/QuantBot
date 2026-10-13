"""Walk-forward analysis using the unchanged Phase 4 execution engine."""

import json
from decimal import Decimal, localcontext
from hashlib import sha256
from statistics import median

from app.backtesting.engine import BacktestEngine
from app.backtesting.schemas import PerformanceMetrics, SimulatedFill
from app.edge.ledger import ContinuousLedger, ScheduledWindow, simulate_oos
from app.edge.schemas import EdgeConfig
from app.market_data.schemas import CandleData
from app.research_policy import HISTORICAL_INTERVALS, HOLDOUT_START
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
    ledger: ContinuousLedger,
) -> dict[str, object]:
    aggregate = _metrics(ledger.metrics, ledger.fills)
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
    aggregate.update(
        regimes=regime_results,
        trade_count_buckets=trade_count_buckets,
        median_window_net_return=str(median(returns)),
        worst_window_net_return=str(returns[0]),
        positive_window_fraction=str(sum(value > 0 for value in returns) / Decimal(len(returns))),
        window_count=len(windows),
    )
    return aggregate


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
        if backtest.interval in HISTORICAL_INTERVALS and history[-1].close_time >= HOLDOUT_START:
            raise ValueError("historical research holdout cannot be evaluated")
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
                type(backtest).model_validate(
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
        plans: list[dict[str, object]] = []
        schedule: list[ScheduledWindow] = []
        for start in range(
            0,
            len(history) - config.training_candles - config.testing_candles + 1,
            config.testing_candles,
        ):
            train_end = start + config.training_candles
            test_end = train_end + config.testing_candles
            training = history[start:train_end]
            training_runs = [
                self.engine.run(
                    strategy,
                    type(backtest).model_validate(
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
            schedule.append(ScheduledWindow(start, train_end, test_end, strategies[chosen]))
            plans.append(
                {
                    "index": len(plans),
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
                    "candidate_training_scores": [
                        str(run.metrics.net_return - run.metrics.max_drawdown)
                        for run in training_runs
                    ],
                }
            )
        ledger = simulate_oos(self.engine, backtest, history, schedule, run_identity)
        windows = []
        for plan, completed in zip(plans, ledger.windows, strict=True):
            windows.append(
                {
                    **plan,
                    "portfolio_basis": "continuous_oos",
                    "training_basis": "independent_training_simulation",
                    "starting_equity": str(completed.starting_equity),
                    "testing": _metrics(completed.metrics, completed.fills),
                    "pending_action_at_end": completed.pending_action_at_end,
                    "orders": [order.model_dump(mode="json") for order in completed.orders],
                    "fills": [fill.model_dump(mode="json") for fill in completed.fills],
                    "equity": [point.model_dump(mode="json") for point in completed.equity],
                }
            )
        aggregate = _aggregate(windows, ledger)
        scenario_returns = {"base": str(ledger.metrics.net_return)}
        for name, scenario_config in scenario_configs[1:]:
            stressed = simulate_oos(
                self.engine, scenario_config, history, schedule, f"{run_identity}:{name}"
            )
            scenario_returns[name] = str(stressed.metrics.net_return)
        sensitivity = []
        for index, parameters_for_strategy in enumerate(parameters):
            fixed_schedule = [
                ScheduledWindow(
                    item.training_start, item.testing_start, item.testing_end, strategies[index]
                )
                for item in schedule
            ]
            alternative = simulate_oos(
                self.engine, backtest, history, fixed_schedule, f"{run_identity}:candidate:{index}"
            )
            sensitivity.append(
                {
                    "parameters": parameters_for_strategy,
                    "compounded_oos_return": str(alternative.metrics.net_return),
                    "portfolio_basis": "continuous_fixed_candidate_diagnostic",
                }
            )
        warnings: list[str] = []
        if aggregate["closed_trade_count"] < 30:
            warnings.append("small_sample_fewer_than_30_closed_trades")
        if ledger.metrics.open_position:
            warnings.append("final_oos_position_marked_to_market_without_liquidation")
        if any(
            plans[index]["selected_parameters"] != plans[index + 1]["selected_parameters"]
            and (
                ledger.windows[index].metrics.open_position
                or ledger.windows[index].pending_action_at_end
            )
            for index in range(len(plans) - 1)
        ):
            warnings.append("parameter_change_with_position_or_pending_signal_carried")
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
        unused = len(history) - (schedule[-1].testing_end)
        return {
            "dataset_hash": self.engine._dataset_hash(history),
            "evaluated_dataset_hash": self.engine._dataset_hash(
                history[: schedule[-1].testing_end]
            ),
            "candle_count": len(history),
            "unused_tail_candles": unused,
            "portfolio_basis": "single_funded_continuous_oos_ledger",
            "selection_rule": (
                "max(training_net_return - training_max_drawdown), tie: first candidate"
            ),
            "position_boundary_rule": (
                "carry cash, position and pending close signal; the prior strategy signal "
                "executes at the next OOS open before the new strategy can signal"
            ),
            "regime_rule": (
                "prior 48 training candles only; mean absolute return > 0.003 volatile, "
                "drift/path >= 0.45 trending, else sideways"
            ),
            "buy_hold_rule": (
                "one purchase at first OOS open with configured costs; carry through all "
                "OOS windows and mark the final holding to market"
            ),
            "windows": windows,
            "aggregate": aggregate,
            "cost_scenarios": scenario_returns,
            "parameter_sensitivity": sensitivity,
            "previous_attempts": previous_attempts,
            "warnings": warnings,
        }
