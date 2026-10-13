"""One funded out-of-sample portfolio across chronological walk-forward windows."""

from dataclasses import dataclass
from decimal import Decimal

from app.backtesting.engine import BacktestEngine
from app.backtesting.execution import ExecutionSimulator, RiskManager
from app.backtesting.portfolio import Portfolio
from app.backtesting.schemas import (
    BacktestConfig,
    EquityPoint,
    OrderStatus,
    PerformanceMetrics,
    SimulatedFill,
    SimulatedOrder,
)
from app.market_data.schemas import CandleData
from app.strategies.base import Strategy
from app.strategies.schemas import Signal, SignalAction


@dataclass(frozen=True)
class ScheduledWindow:
    training_start: int
    testing_start: int
    testing_end: int
    strategy: Strategy


@dataclass
class WindowLedger:
    metrics: PerformanceMetrics
    starting_equity: Decimal
    orders: list[SimulatedOrder]
    fills: list[SimulatedFill]
    equity: list[EquityPoint]
    pending_action_at_end: str | None


@dataclass
class ContinuousLedger:
    metrics: PerformanceMetrics
    windows: list[WindowLedger]
    orders: list[SimulatedOrder]
    fills: list[SimulatedFill]
    equity: list[EquityPoint]


def simulate_oos(
    engine: BacktestEngine,
    config: BacktestConfig,
    history: list[CandleData],
    schedule: list[ScheduledWindow],
    run_identity: str,
) -> ContinuousLedger:
    """Execute each close signal at the next OOS open, including across a fold boundary.

    The initial training signal is never traded. A pending signal retains its
    originating strategy when the next fold selects different parameters.
    """
    portfolio = Portfolio(config.initial_capital)
    gross = Portfolio(config.initial_capital)
    buy_hold = Portfolio(config.initial_capital)
    execution = ExecutionSimulator(config.slippage_bps, config.spread_bps)
    risk = RiskManager(config.minimum_capital, config.allocation)
    first_candle = history[schedule[0].testing_start]
    benchmark_quote = execution.quote(SignalAction.BUY, first_candle.open)
    buy_hold.buy(benchmark_quote.execution_price, Decimal(1), config.commission_rate)

    all_orders: list[SimulatedOrder] = []
    all_fills: list[SimulatedFill] = []
    all_equity: list[EquityPoint] = []
    windows: list[WindowLedger] = []
    pending: tuple[Signal, CandleData, str] | None = None

    for window_number, window in enumerate(schedule):
        fold = history[window.training_start : window.testing_end]
        signals = window.strategy.evaluate(fold, fold[-1].close_time)
        if len(signals) != len(fold):
            raise ValueError("strategy must return one signal per candle")
        run_id = f"{run_identity}:{window_number}:base"
        if all_equity:
            previous = all_equity[-1]
            start_equity = previous.equity
            start_benchmark = previous.buy_hold_equity
            start_gross = gross.equity(previous.close_price)
            baseline = previous.model_copy(deep=True)
        else:
            start_equity = config.initial_capital
            start_benchmark = config.initial_capital
            start_gross = config.initial_capital
            baseline = EquityPoint(
                segment="testing",
                time=first_candle.open_time,
                cash=config.initial_capital,
                asset_quantity=Decimal(0),
                close_price=first_candle.open,
                equity=config.initial_capital,
                buy_hold_equity=config.initial_capital,
            )
        orders: list[SimulatedOrder] = []
        fills: list[SimulatedFill] = []
        points: list[EquityPoint] = []
        for index in range(window.testing_start, window.testing_end):
            candle = history[index]
            if pending is not None:
                signal, signal_candle, signal_run_id = pending
                if signal.action is not SignalAction.HOLD:
                    order, fill = engine._execute_signal(
                        signal,
                        signal_candle,
                        candle,
                        portfolio,
                        gross,
                        execution,
                        risk,
                        config,
                        signal_run_id,
                        "testing",
                    )
                    orders.append(order)
                    all_orders.append(order)
                    if fill is not None:
                        fills.append(fill)
                        all_fills.append(fill)
            point = EquityPoint(
                segment="testing",
                time=candle.close_time,
                cash=portfolio.cash,
                asset_quantity=portfolio.position.quantity,
                close_price=candle.close,
                equity=portfolio.equity(candle.close),
                buy_hold_equity=buy_hold.equity(candle.close),
            )
            points.append(point)
            all_equity.append(point)
            signal = signals[index - window.training_start]
            if signal.candle_open_time != candle.open_time:
                raise ValueError("strategy signal does not match its candle")
            pending = (signal, candle, run_id)
        final_price = history[window.testing_end - 1].close
        gross_final = start_equity * gross.equity(final_price) / start_gross
        local_points = [baseline, *(point.model_copy(deep=True) for point in points)]
        metrics = engine.analyzer.analyze(
            initial_capital=start_equity,
            equity=local_points,
            gross_final_equity=gross_final,
            fills=fills,
            interval=config.interval,
        )
        metrics = metrics.model_copy(
            update={
                "buy_hold_return": points[-1].buy_hold_equity / start_benchmark - 1,
                "exposure": Decimal(sum(point.asset_quantity > 0 for point in points))
                / Decimal(len(points)),
            }
        )
        windows.append(
            WindowLedger(
                metrics=metrics,
                starting_equity=start_equity,
                orders=orders,
                fills=fills,
                equity=points,
                pending_action_at_end=(
                    pending[0].action.value if pending[0].action is not SignalAction.HOLD else None
                ),
            )
        )

    # No future OOS candle exists: preserve the pending action as unfilled.
    if pending is not None and pending[0].action is not SignalAction.HOLD:
        signal, signal_candle, signal_run_id = pending
        unfilled = SimulatedOrder(
            segment="testing",
            order_id=engine._order_id(signal_run_id, signal),
            action=signal.action,
            signal_time=signal_candle.close_time,
            order_time=signal_candle.close_time,
            execution_time=None,
            status=OrderStatus.UNFILLED_NO_NEXT_CANDLE,
            reason="no_next_continuous_candle",
        )
        all_orders.append(unfilled)
        windows[-1].orders.append(unfilled)
    ids = [fill.order_id for fill in all_fills]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate out-of-sample fill")
    metrics = engine.analyzer.analyze(
        initial_capital=config.initial_capital,
        equity=all_equity,
        gross_final_equity=gross.equity(history[schedule[-1].testing_end - 1].close),
        fills=all_fills,
        interval=config.interval,
    )
    return ContinuousLedger(metrics, windows, all_orders, all_fills, all_equity)
