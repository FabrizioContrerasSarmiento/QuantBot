"""Single-asset spot portfolio with strict accounting invariants."""

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_DOWN, Decimal, localcontext

from app.backtesting.precision import QUANTUM, cost, positive_settlement, settle, stored

STORAGE_QUANTUM = QUANTUM


@dataclass
class Position:
    quantity: Decimal = Decimal(0)
    cost_basis: Decimal = Decimal(0)


@dataclass
class PortfolioTransaction:
    quantity: Decimal
    notional: Decimal
    commission: Decimal
    cash_before: Decimal
    cash_after: Decimal
    position_before: Decimal
    position_after: Decimal
    realized_pnl: Decimal | None


class Portfolio:
    """Cash plus one spot asset; no debt, leverage, shorts or pyramiding."""

    def __init__(self, initial_capital: Decimal) -> None:
        if initial_capital <= 0:
            raise ValueError("initial_capital must be positive")
        stored(initial_capital, "initial_capital")
        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.position = Position()
        self.realized_pnl = Decimal(0)
        self.total_commissions = Decimal(0)

    def buy(
        self, price: Decimal, allocation: Decimal, commission_rate: Decimal
    ) -> PortfolioTransaction:
        if self.position.quantity != 0:
            raise ValueError("position already open")
        if price <= 0 or not Decimal(0) < allocation <= Decimal(1) or not 0 <= commission_rate <= 1:
            raise ValueError("invalid buy parameters")
        stored(price, "execution_price")
        cash_before = self.cash
        with localcontext() as context:
            context.prec = 80
            budget = cash_before * allocation
            quantity = (budget / (Decimal(1) + commission_rate) / price).quantize(
                QUANTUM, rounding=ROUND_DOWN
            )
            if quantity < QUANTUM:
                raise ValueError("quantity is below persisted precision")
            # Cash settlement is rounded down, fee rounded up. Both are fixed on
            # the database grid before any position or cash is changed.
            while True:
                notional = positive_settlement(quantity * price, "BUY notional")
                commission = cost(notional * commission_rate, "BUY commission")
                if notional + commission <= budget:
                    break
                steps = ((notional + commission - budget) / (price * QUANTUM)).to_integral_value(
                    rounding=ROUND_CEILING
                )
                quantity -= max(steps, Decimal(1)) * QUANTUM
                if quantity < QUANTUM:
                    raise ValueError("quantity is below persisted precision")
            stored(quantity, "BUY quantity")
            self.cash = stored(cash_before - notional - commission, "cash")
            self.position = Position(quantity=quantity, cost_basis=notional + commission)
            self.total_commissions = stored(self.total_commissions + commission, "commissions")
        self._validate()
        return PortfolioTransaction(
            quantity=quantity,
            notional=notional,
            commission=commission,
            cash_before=cash_before,
            cash_after=self.cash,
            position_before=Decimal(0),
            position_after=quantity,
            realized_pnl=None,
        )

    def sell(self, price: Decimal, commission_rate: Decimal) -> PortfolioTransaction:
        if price <= 0 or not 0 <= commission_rate <= 1:
            raise ValueError("invalid sell price")
        stored(price, "execution_price")
        quantity = self.position.quantity
        if quantity <= 0:
            raise ValueError("no asset available")
        cash_before = self.cash
        cost_basis = self.position.cost_basis
        with localcontext() as context:
            context.prec = 80
            notional = positive_settlement(quantity * price, "SELL notional")
            commission = cost(notional * commission_rate, "SELL commission")
            proceeds = notional - commission
            realized = proceeds - cost_basis
            self.cash = stored(self.cash + proceeds, "cash")
            self.position = Position()
            self.realized_pnl = stored(self.realized_pnl + realized, "realized_pnl")
            self.total_commissions = stored(self.total_commissions + commission, "commissions")
        self._validate()
        return PortfolioTransaction(
            quantity=quantity,
            notional=notional,
            commission=commission,
            cash_before=cash_before,
            cash_after=self.cash,
            position_before=quantity,
            position_after=Decimal(0),
            realized_pnl=realized,
        )

    def equity(self, mark_price: Decimal) -> Decimal:
        if mark_price <= 0:
            raise ValueError("mark price must be positive")
        stored(mark_price, "close_price")
        with localcontext() as context:
            context.prec = 80
            return stored(
                self.cash + settle(self.position.quantity * mark_price, "mark value"), "equity"
            )

    def _validate(self) -> None:
        if self.cash < 0:
            raise AssertionError("cash cannot be negative")
        if self.position.quantity < 0:
            raise AssertionError("spot quantity cannot be negative")
        if self.position.quantity == 0 and self.position.cost_basis != 0:
            raise AssertionError("flat position cannot retain cost basis")
