"""Persisted spot ledger precision: NUMERIC(38, 18) for money, prices and units."""

from decimal import ROUND_DOWN, ROUND_UP, Decimal, localcontext

QUANTUM = Decimal("1e-18")
MAX_MAGNITUDE = Decimal("1e20")  # 20 integral digits in NUMERIC(38, 18)


def stored(value: Decimal, name: str) -> Decimal:
    """Require exact storage; PostgreSQL must never change an accepted value."""
    with localcontext() as context:
        context.prec = 80
        if not value.is_finite() or abs(value) >= MAX_MAGNITUDE or value != value.quantize(QUANTUM):
            raise ValueError(f"{name} is not representable as NUMERIC(38,18)")
    return value


def settle(value: Decimal, name: str, *, rounding: str = ROUND_DOWN) -> Decimal:
    if not value.is_finite() or abs(value) >= MAX_MAGNITUDE:
        raise ValueError(f"{name} exceeds persisted precision")
    with localcontext() as context:
        context.prec = 80
        return stored(value.quantize(QUANTUM, rounding=rounding), name)


def positive_settlement(value: Decimal, name: str) -> Decimal:
    result = settle(value, name)
    if result <= 0:
        raise ValueError(f"{name} is below persisted precision")
    return result


def cost(value: Decimal, name: str) -> Decimal:
    return settle(value, name, rounding=ROUND_UP)
