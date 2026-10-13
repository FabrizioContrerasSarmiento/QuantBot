"""Performance metrics with explicit undefined values."""

from decimal import Decimal

from app.backtesting.precision import settle
from app.backtesting.schemas import EquityPoint, PerformanceMetrics, SimulatedFill
from app.strategies.schemas import SignalAction

PERIODS_PER_YEAR = {
    "1m": Decimal(525600),
    "5m": Decimal(105120),
    "1h": Decimal(8760),
    "4h": Decimal(2190),
}


class PerformanceAnalyzer:
    def analyze(
        self,
        *,
        initial_capital: Decimal,
        equity: list[EquityPoint],
        gross_final_equity: Decimal,
        fills: list[SimulatedFill],
        interval: str,
    ) -> PerformanceMetrics:
        if not equity:
            raise ValueError("equity curve cannot be empty")
        peak = equity[0].equity
        max_drawdown = Decimal(0)
        exposed = 0
        for point in equity:
            peak = max(peak, point.equity)
            point.drawdown = (
                settle((peak - point.equity) / peak, "drawdown") if peak > 0 else Decimal(0)
            )
            max_drawdown = max(max_drawdown, point.drawdown)
            exposed += int(point.asset_quantity > 0)
        returns = [
            equity[index].equity / equity[index - 1].equity - Decimal(1)
            for index in range(1, len(equity))
            if equity[index - 1].equity > 0
        ]
        closed_results = [
            fill.realized_pnl
            for fill in fills
            if fill.action is SignalAction.SELL and fill.realized_pnl is not None
        ]
        gains = [value for value in closed_results if value > 0]
        losses = [value for value in closed_results if value < 0]
        final_equity = equity[-1].equity
        return PerformanceMetrics(
            initial_capital=initial_capital,
            final_equity=final_equity,
            net_return=final_equity / initial_capital - Decimal(1),
            gross_return_for_net_accepted_orders=(
                gross_final_equity / initial_capital - Decimal(1)
            ),
            total_commissions=sum((fill.commission for fill in fills), Decimal(0)),
            estimated_spread_slippage_costs=sum(
                (fill.estimated_execution_cost for fill in fills), Decimal(0)
            ),
            max_drawdown=max_drawdown,
            execution_count=len(fills),
            closed_trade_count=len(closed_results),
            win_rate=(Decimal(len(gains)) / Decimal(len(closed_results)))
            if closed_results
            else None,
            average_gain=sum(gains, Decimal(0)) / Decimal(len(gains)) if gains else None,
            average_loss=sum(losses, Decimal(0)) / Decimal(len(losses)) if losses else None,
            profit_factor=(sum(gains, Decimal(0)) / abs(sum(losses, Decimal(0))))
            if losses
            else None,
            sharpe_ratio=self._sharpe(returns, interval),
            exposure=Decimal(exposed) / Decimal(len(equity)),
            buy_hold_return=equity[-1].buy_hold_equity / initial_capital - Decimal(1),
            open_position=equity[-1].asset_quantity > 0,
        )

    @staticmethod
    def _sharpe(returns: list[Decimal], interval: str) -> Decimal | None:
        if len(returns) < 2:
            return None
        mean = sum(returns, Decimal(0)) / Decimal(len(returns))
        variance = sum(((value - mean) ** 2 for value in returns), Decimal(0)) / Decimal(
            len(returns) - 1
        )
        if variance == 0:
            return None
        return mean / variance.sqrt() * PERIODS_PER_YEAR[interval].sqrt()
