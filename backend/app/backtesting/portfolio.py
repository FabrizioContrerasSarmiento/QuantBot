"""Single-asset spot portfolio with strict accounting invariants."""

from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal, localcontext

STORAGE_QUANTUM = Decimal("0.000000000000000001")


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
        if price <= 0 or not Decimal(0) < allocation <= Decimal(1):
            raise ValueError("invalid buy parameters")
        cash_before = self.cash
        budget = cash_before * allocation
        with localcontext() as context:
            context.prec = 50
            notional = (budget / (Decimal(1) + commission_rate)).quantize(
                STORAGE_QUANTUM, rounding=ROUND_DOWN
            )
            commission = notional * commission_rate
            quantity = notional / price
            if notional + commission > cash_before:
                notional -= STORAGE_QUANTUM
                commission = notional * commission_rate
                quantity = notional / price
        if quantity < STORAGE_QUANTUM or notional < STORAGE_QUANTUM:
            raise ValueError("quantity or notional is below persisted precision")
        if quantity <= 0 or notional + commission > cash_before:
            raise ValueError("insufficient cash")
        self.cash -= notional + commission
        self.position = Position(quantity=quantity, cost_basis=notional + commission)
        self.total_commissions += commission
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
        if price <= 0:
            raise ValueError("invalid sell price")
        quantity = self.position.quantity
        if quantity <= 0:
            raise ValueError("no asset available")
        cash_before = self.cash
        cost_basis = self.position.cost_basis
        notional = quantity * price
        commission = notional * commission_rate
        proceeds = notional - commission
        realized = proceeds - cost_basis
        self.cash += proceeds
        self.position = Position()
        self.realized_pnl += realized
        self.total_commissions += commission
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
        return self.cash + self.position.quantity * mark_price

    def _validate(self) -> None:
        if self.cash < 0:
            raise AssertionError("cash cannot be negative")
        if self.position.quantity < 0:
            raise AssertionError("spot quantity cannot be negative")
        if self.position.quantity == 0 and self.position.cost_basis != 0:
            raise AssertionError("flat position cannot retain cost basis")
