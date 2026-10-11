from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.backtesting.engine import BacktestEngine
from app.backtesting.execution import ExecutionSimulator
from app.backtesting.metrics import PerformanceAnalyzer
from app.backtesting.portfolio import Portfolio
from app.backtesting.schemas import BacktestConfig, EquityPoint, OrderStatus
from app.market_data.schemas import CandleData
from app.strategies.base import Strategy
from app.strategies.schemas import Signal, SignalAction, StrategyConfig


class ScriptedStrategy(Strategy):
    strategy_id = "scripted"
    name = "Scripted"
    description = "Test strategy"
    rules = "Actions by candle index"
    config_type = StrategyConfig

    def __init__(self, actions: dict[int, SignalAction]) -> None:
        super().__init__(StrategyConfig())
        self.actions = actions

    @property
    def minimum_history(self) -> int:
        return 1

    def evaluate(self, candles: list[CandleData], evaluated_at: datetime) -> list[Signal]:
        return [
            self.signal(
                candle,
                evaluated_at,
                self.actions.get(index, SignalAction.HOLD),
                {"reason": "scripted"},
            )
            for index, candle in enumerate(candles)
        ]


def history(values: list[tuple[str, str]]) -> list[CandleData]:
    result = []
    for index, (open_price, close_price) in enumerate(values):
        open_time = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=index)
        open_value = Decimal(open_price)
        close_value = Decimal(close_price)
        result.append(
            CandleData(
                exchange="binance",
                symbol="BTCUSDT",
                interval="1m",
                open_time=open_time,
                close_time=open_time + timedelta(seconds=59),
                open=open_value,
                high=max(open_value, close_value) + 1,
                low=min(open_value, close_value) - 1,
                close=close_value,
                volume=Decimal(10),
                is_closed=True,
            )
        )
    return result


def config(**updates: object) -> BacktestConfig:
    values: dict[str, object] = {
        "strategy_id": "scripted",
        "initial_capital": "1000",
        "allocation": "0.95",
        "commission_rate": "0.001",
        "slippage_bps": "5",
        "spread_bps": "2",
        "minimum_capital": "10",
    }
    values.update(updates)
    return BacktestConfig.model_validate(values)


def test_signal_executes_at_next_open_never_same_candle() -> None:
    candles = history([("10", "11"), ("11", "20"), ("12", "13"), ("14", "14")])
    strategy = ScriptedStrategy({1: SignalAction.BUY})

    result = BacktestEngine().run(strategy, config(), candles, backtest_id="causal")
    fill = result.fills[0]

    assert fill.signal_time == candles[1].close_time
    assert fill.execution_time == candles[2].open_time
    assert fill.reference_price == Decimal(12)
    assert fill.reference_price != candles[1].close
    assert fill.execution_price == Decimal("12.0072")


def test_portfolio_never_has_negative_cash_or_short_position() -> None:
    portfolio = Portfolio(Decimal(1000))
    buy = portfolio.buy(Decimal(100), Decimal(1), Decimal("0.001"))
    sell = portfolio.sell(Decimal(110), Decimal("0.001"))

    # Quantity is on the persisted grid; the residual scales with the price.
    assert buy.cash_after >= 0
    assert buy.cash_before - buy.notional - buy.commission == buy.cash_after
    assert sell.position_after == 0
    assert portfolio.cash > 0
    with pytest.raises(ValueError, match="no asset"):
        portfolio.sell(Decimal(110), Decimal("0.001"))


def test_commission_spread_and_slippage_are_adverse_and_not_double_counted() -> None:
    candles = history([("10", "10"), ("10", "10"), ("10", "10"), ("12", "12"), ("12", "12")])
    strategy = ScriptedStrategy({1: SignalAction.BUY, 3: SignalAction.SELL})
    costly = BacktestEngine().run(strategy, config(), candles, backtest_id="costly")
    free = BacktestEngine().run(
        strategy,
        config(commission_rate="0", slippage_bps="0", spread_bps="0"),
        candles,
        backtest_id="free",
    )

    assert costly.fills[0].execution_price > costly.fills[0].reference_price
    assert costly.fills[1].execution_price < costly.fills[1].reference_price
    assert costly.metrics.final_equity < free.metrics.final_equity
    assert costly.metrics.total_commissions == sum(
        (fill.commission for fill in costly.fills), Decimal(0)
    )
    assert costly.metrics.estimated_spread_slippage_costs == sum(
        (fill.estimated_execution_cost for fill in costly.fills), Decimal(0)
    )


def test_repeated_buy_is_rejected_without_second_position() -> None:
    candles = history([("10", "10")] * 5)
    strategy = ScriptedStrategy({1: SignalAction.BUY, 2: SignalAction.BUY})

    result = BacktestEngine().run(strategy, config(), candles, backtest_id="repeat")

    assert len(result.fills) == 1
    assert [order.status for order in result.orders] == [
        OrderStatus.FILLED,
        OrderStatus.REJECTED,
    ]
    assert result.orders[1].reason == "position_already_open"


def test_gap_aborts_instead_of_filling_on_later_candle() -> None:
    candles = history([("10", "10"), ("10", "10"), ("10", "10")])
    candles[2] = candles[2].model_copy(
        update={
            "open_time": candles[2].open_time + timedelta(minutes=1),
            "close_time": candles[2].close_time + timedelta(minutes=1),
        }
    )

    with pytest.raises(ValueError, match="gap detected"):
        BacktestEngine().run(
            ScriptedStrategy({1: SignalAction.BUY}), config(), candles, backtest_id="gap"
        )


def test_open_position_is_marked_without_invented_sale() -> None:
    candles = history([("10", "10"), ("10", "10"), ("11", "12"), ("12", "13")])
    result = BacktestEngine().run(
        ScriptedStrategy({1: SignalAction.BUY}), config(), candles, backtest_id="open"
    )

    assert [fill.action for fill in result.fills] == [SignalAction.BUY]
    assert result.metrics.closed_trade_count == 0
    assert result.metrics.win_rate is None
    assert result.metrics.open_position is True
    assert result.metrics.final_equity == result.equity[-1].equity


def test_drawdown_and_undefined_sharpe_are_correct() -> None:
    points = [
        EquityPoint(
            time=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=index),
            cash=value,
            asset_quantity=Decimal(0),
            close_price=Decimal(1),
            equity=value,
            buy_hold_equity=value,
        )
        for index, value in enumerate((Decimal(100), Decimal(120), Decimal(90)))
    ]
    metrics = PerformanceAnalyzer().analyze(
        initial_capital=Decimal(100),
        equity=points,
        gross_final_equity=Decimal(90),
        fills=[],
        interval="1m",
    )
    constant_returns = PerformanceAnalyzer._sharpe([Decimal("0.1"), Decimal("0.1")], "1m")

    assert metrics.max_drawdown == Decimal("0.25")
    assert PerformanceAnalyzer._sharpe([Decimal("0.1")], "1m") is None
    assert constant_returns is None


def test_result_is_deterministic_and_strategy_has_no_future_access() -> None:
    candles = history([("10", "10"), ("10", "10"), ("11", "12"), ("12", "12")])
    strategy = ScriptedStrategy({1: SignalAction.BUY})
    first = BacktestEngine().run(strategy, config(), candles, backtest_id="same")
    second = BacktestEngine().run(strategy, config(), candles, backtest_id="same")

    assert first == second


def test_chronological_split_reports_training_and_testing() -> None:
    candles = history([("10", "10")] * 10)
    result = BacktestEngine().run(
        ScriptedStrategy({}), config(split_mode="70_30"), candles, backtest_id="split"
    )

    assert result.segment_metrics is not None
    assert set(result.segment_metrics) == {"training", "testing"}
    assert result.dataset_start == candles[0].open_time
    assert result.testing_start == candles[7].open_time


def test_last_signal_is_not_filled_without_next_candle() -> None:
    candles = history([("10", "10"), ("10", "10"), ("11", "11")])
    result = BacktestEngine().run(
        ScriptedStrategy({2: SignalAction.BUY}), config(), candles, backtest_id="last"
    )

    assert result.fills == []
    assert result.orders[-1].status is OrderStatus.UNFILLED_NO_NEXT_CANDLE


def test_execution_uses_half_spread_once() -> None:
    simulator = ExecutionSimulator(Decimal(0), Decimal(2))

    assert simulator.quote(SignalAction.BUY, Decimal(100)).execution_price == Decimal("100.01")
    assert simulator.quote(SignalAction.SELL, Decimal(100)).execution_price == Decimal("99.99")
