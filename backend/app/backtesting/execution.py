"""Conservative market-order execution assumptions over OHLCV candles."""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from app.backtesting.precision import cost, positive_settlement, stored
from app.strategies.schemas import SignalAction

BASIS_POINTS = Decimal(10000)


@dataclass(frozen=True)
class ExecutionQuote:
    reference_price: Decimal
    execution_price: Decimal
    adverse_rate: Decimal


class ExecutionSimulator:
    """Apply slippage plus half-spread once, always against the portfolio."""

    def __init__(self, slippage_bps: Decimal, spread_bps: Decimal) -> None:
        if slippage_bps < 0 or spread_bps < 0:
            raise ValueError("execution costs cannot be negative")
        with localcontext() as context:
            context.prec = 80
            self.adverse_rate = (slippage_bps + spread_bps / Decimal(2)) / BASIS_POINTS

    def quote(self, action: SignalAction, reference_price: Decimal) -> ExecutionQuote:
        if reference_price <= 0:
            raise ValueError("reference price must be positive")
        with localcontext() as context:
            context.prec = 80
            if action is SignalAction.BUY:
                execution_price = reference_price * (Decimal(1) + self.adverse_rate)
            elif action is SignalAction.SELL:
                execution_price = reference_price * (Decimal(1) - self.adverse_rate)
            else:
                raise ValueError("HOLD cannot be executed")
            stored(reference_price, "reference_price")
            execution_price = (
                cost(execution_price, "BUY execution_price")
                if action is SignalAction.BUY
                else positive_settlement(execution_price, "SELL execution_price")
            )
        return ExecutionQuote(reference_price, execution_price, self.adverse_rate)


class RiskManager:
    """Initial spot-only limits."""

    def __init__(self, minimum_capital: Decimal, maximum_allocation: Decimal) -> None:
        self.minimum_capital = minimum_capital
        self.maximum_allocation = maximum_allocation

    def validate_buy(self, cash: Decimal, has_position: bool) -> str | None:
        if has_position:
            return "position_already_open"
        if cash < self.minimum_capital:
            return "cash_below_minimum_capital"
        if not Decimal(0) < self.maximum_allocation <= Decimal(1):
            return "invalid_allocation"
        return None

    @staticmethod
    def validate_sell(quantity: Decimal) -> str | None:
        return None if quantity > 0 else "no_asset_available"
