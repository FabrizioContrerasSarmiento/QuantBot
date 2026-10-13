"""Causal backtest orchestration: close signal T fills only at open T+1."""

import json
from datetime import timedelta
from decimal import Decimal, localcontext
from hashlib import sha256
from uuid import uuid4

from app.backtesting.execution import ExecutionSimulator, RiskManager
from app.backtesting.metrics import PerformanceAnalyzer
from app.backtesting.portfolio import Portfolio
from app.backtesting.precision import settle
from app.backtesting.schemas import (
    BacktestConfig,
    BacktestResult,
    EquityPoint,
    OrderStatus,
    PerformanceMetrics,
    Segment,
    SimulatedFill,
    SimulatedOrder,
)
from app.market_data.schemas import SUPPORTED_INTERVALS, CandleData
from app.research_policy import check_research_candles
from app.strategies.base import Strategy
from app.strategies.schemas import Signal, SignalAction


class BacktestEngine:
    """Run deterministic long-only spot simulations over confirmed OHLCV history."""

    def __init__(self, analyzer: PerformanceAnalyzer | None = None) -> None:
        self.analyzer = analyzer or PerformanceAnalyzer()

    def run(
        self,
        strategy: Strategy,
        config: BacktestConfig,
        candles: list[CandleData],
        *,
        backtest_id: str | None = None,
    ) -> BacktestResult:
        with localcontext() as context:
            context.prec = 80
            return self._run(strategy, config, candles, backtest_id=backtest_id)

    def _run(
        self,
        strategy: Strategy,
        config: BacktestConfig,
        candles: list[CandleData],
        *,
        backtest_id: str | None = None,
    ) -> BacktestResult:
        history = self._validate_history(candles, config.interval)
        check_research_candles(history)
        if len(history) < strategy.minimum_history + 1:
            raise ValueError(
                f"insufficient history: need at least {strategy.minimum_history + 1} candles"
            )
        run_id = backtest_id or str(uuid4())
        config_values, config_hash = self.config_identity(config, strategy)
        dataset_hash = self._dataset_hash(history)
        if config.split_mode == "70_30":
            split = int(len(history) * Decimal("0.70"))
            if split < strategy.minimum_history + 1 or len(history) - split < 2:
                raise ValueError("insufficient history for chronological 70/30 split")
            training = self._simulate(strategy, config, history[:split], 0, run_id, "training")
            testing = self._simulate(strategy, config, history, split, run_id, "testing")
            metrics = testing[0]
            segment_metrics = {"training": training[0], "testing": testing[0]}
            orders = training[1] + testing[1]
            fills = training[2] + testing[2]
            equity = training[3] + testing[3]
            dataset_start = history[0].open_time
            testing_start = history[split].open_time
        else:
            metrics, orders, fills, equity = self._simulate(strategy, config, history, 0, run_id)
            segment_metrics = None
            dataset_start = history[0].open_time
            testing_start = None
        return BacktestResult(
            backtest_id=run_id,
            strategy_id=strategy.strategy_id,
            strategy_config=config_values["strategy_parameters"],
            config_hash=config_hash,
            dataset_hash=dataset_hash,
            exchange=history[0].exchange,
            symbol=history[0].symbol,
            interval=history[0].interval,
            dataset_start=dataset_start,
            testing_start=testing_start,
            dataset_end=history[-1].close_time,
            candle_count=len(history),
            candles=history,
            metrics=metrics,
            segment_metrics=segment_metrics,
            orders=orders,
            fills=fills,
            equity=equity,
        )

    def _simulate(
        self,
        strategy: Strategy,
        config: BacktestConfig,
        candles: list[CandleData],
        active_start: int,
        run_id: str,
        segment: Segment = "full",
    ) -> tuple[PerformanceMetrics, list[SimulatedOrder], list[SimulatedFill], list[EquityPoint]]:
        signals = strategy.evaluate(candles, candles[-1].close_time)
        portfolio = Portfolio(config.initial_capital)
        gross = Portfolio(config.initial_capital)
        buy_hold = Portfolio(config.initial_capital)
        execution = ExecutionSimulator(config.slippage_bps, config.spread_bps)
        risk = RiskManager(config.minimum_capital, config.allocation)
        buy_hold_quote = execution.quote(SignalAction.BUY, candles[active_start].open)
        buy_hold.buy(buy_hold_quote.execution_price, Decimal(1), config.commission_rate)
        orders: list[SimulatedOrder] = []
        fills: list[SimulatedFill] = []
        equity: list[EquityPoint] = []
        for index in range(active_start, len(candles)):
            candle = candles[index]
            signal_index = index - 1
            if signal_index >= active_start:
                signal = signals[signal_index]
                if signal.action is not SignalAction.HOLD:
                    order, fill = self._execute_signal(
                        signal,
                        candles[signal_index],
                        candle,
                        portfolio,
                        gross,
                        execution,
                        risk,
                        config,
                        run_id,
                        segment,
                    )
                    orders.append(order)
                    if fill is not None:
                        fills.append(fill)
            equity.append(
                EquityPoint(
                    segment=segment,
                    time=candle.close_time,
                    cash=portfolio.cash,
                    asset_quantity=portfolio.position.quantity,
                    close_price=candle.close,
                    equity=portfolio.equity(candle.close),
                    buy_hold_equity=buy_hold.equity(candle.close),
                )
            )
        last_signal = signals[-1]
        if last_signal.action is not SignalAction.HOLD:
            orders.append(
                SimulatedOrder(
                    segment=segment,
                    order_id=self._order_id(run_id, last_signal),
                    action=last_signal.action,
                    signal_time=candles[-1].close_time,
                    order_time=candles[-1].close_time,
                    execution_time=None,
                    status=OrderStatus.UNFILLED_NO_NEXT_CANDLE,
                    reason="no_next_continuous_candle",
                )
            )
        metrics = self.analyzer.analyze(
            initial_capital=config.initial_capital,
            equity=equity,
            gross_final_equity=gross.equity(candles[-1].close),
            fills=fills,
            interval=config.interval,
        )
        return metrics, orders, fills, equity

    def _execute_signal(
        self,
        signal: Signal,
        signal_candle: CandleData,
        execution_candle: CandleData,
        portfolio: Portfolio,
        gross: Portfolio,
        execution: ExecutionSimulator,
        risk: RiskManager,
        config: BacktestConfig,
        run_id: str,
        segment: Segment,
    ) -> tuple[SimulatedOrder, SimulatedFill | None]:
        if execution_candle.open_time <= signal_candle.close_time:
            raise ValueError("execution must occur after the signal candle closes")
        order_id = self._order_id(run_id, signal)
        rejection = (
            risk.validate_buy(portfolio.cash, portfolio.position.quantity > 0)
            if signal.action is SignalAction.BUY
            else risk.validate_sell(portfolio.position.quantity)
        )
        if rejection is not None:
            return (
                SimulatedOrder(
                    segment=segment,
                    order_id=order_id,
                    action=signal.action,
                    signal_time=signal_candle.close_time,
                    order_time=signal_candle.close_time,
                    execution_time=execution_candle.open_time,
                    status=OrderStatus.REJECTED,
                    reason=rejection,
                ),
                None,
            )
        quote = execution.quote(signal.action, execution_candle.open)
        if signal.action is SignalAction.BUY:
            transaction = portfolio.buy(
                quote.execution_price, config.allocation, config.commission_rate
            )
            gross.buy(quote.reference_price, config.allocation, Decimal(0))
        else:
            transaction = portfolio.sell(quote.execution_price, config.commission_rate)
            gross.sell(quote.reference_price, Decimal(0))
        fill = SimulatedFill(
            segment=segment,
            order_id=order_id,
            action=signal.action,
            signal_time=signal_candle.close_time,
            order_time=signal_candle.close_time,
            execution_time=execution_candle.open_time,
            reference_price=quote.reference_price,
            execution_price=quote.execution_price,
            quantity=transaction.quantity,
            notional=transaction.notional,
            commission=transaction.commission,
            estimated_execution_cost=settle(
                abs(quote.execution_price - quote.reference_price) * transaction.quantity,
                "estimated_execution_cost",
            ),
            cash_before=transaction.cash_before,
            cash_after=transaction.cash_after,
            position_before=transaction.position_before,
            position_after=transaction.position_after,
            realized_pnl=transaction.realized_pnl,
        )
        return (
            SimulatedOrder(
                segment=segment,
                order_id=order_id,
                action=signal.action,
                signal_time=signal_candle.close_time,
                order_time=signal_candle.close_time,
                execution_time=execution_candle.open_time,
                status=OrderStatus.FILLED,
                reason="filled_at_next_candle_open",
            ),
            fill,
        )

    @staticmethod
    def _validate_history(candles: list[CandleData], interval: str) -> list[CandleData]:
        history = sorted(
            (
                CandleData.model_validate(candle.model_dump())
                for candle in candles
                if candle.is_closed
            ),
            key=lambda item: item.open_time,
        )
        if not history:
            raise ValueError("no closed candles")
        keys = [(item.exchange, item.symbol, item.interval, item.open_time) for item in history]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate candles are not allowed")
        market = (history[0].exchange, history[0].symbol, history[0].interval)
        if history[0].interval != interval or any(
            (item.exchange, item.symbol, item.interval) != market for item in history
        ):
            raise ValueError("all candles must belong to the configured market and interval")
        expected = timedelta(milliseconds=SUPPORTED_INTERVALS[interval])
        for previous, current in zip(history, history[1:]):
            if current.open_time - previous.open_time != expected:
                raise ValueError("market data gap detected; backtest aborted")
            if previous.close_time >= current.open_time:
                raise ValueError("market data overlap detected; backtest aborted")
        return history

    @staticmethod
    def _order_id(run_id: str, signal: Signal) -> str:
        value = f"{run_id}:{signal.candle_open_time.isoformat()}:{signal.action.value}"
        return sha256(value.encode()).hexdigest()[:32]

    @staticmethod
    def config_identity(
        config: BacktestConfig, strategy: Strategy
    ) -> tuple[dict[str, object], str]:
        values = config.model_dump(mode="json")
        values["strategy_parameters"] = strategy.config_values
        canonical = json.dumps(values, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return values, sha256(canonical.encode()).hexdigest()

    @staticmethod
    def _dataset_hash(candles: list[CandleData]) -> str:
        rows = [
            [
                candle.exchange,
                candle.symbol,
                candle.interval,
                candle.open_time.isoformat(),
                candle.close_time.isoformat(),
                format(candle.open.normalize(), "f"),
                format(candle.high.normalize(), "f"),
                format(candle.low.normalize(), "f"),
                format(candle.close.normalize(), "f"),
                format(candle.volume.normalize(), "f"),
                candle.is_closed,
            ]
            for candle in candles
        ]
        return sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()
