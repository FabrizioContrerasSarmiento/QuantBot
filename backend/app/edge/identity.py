"""Exact decimal representation for new walk-forward experiment identities."""

from decimal import Decimal
from typing import Any

from pydantic import BaseModel


def canonical_decimal(value: Decimal) -> Decimal:
    """Remove insignificant zeros without using the active decimal context."""
    if not value.is_finite():
        raise ValueError("configuration decimals must be finite")
    if value.is_zero():
        return Decimal(0)
    sign, original_digits, original_exponent = value.as_tuple()
    digits = list(original_digits)
    exponent = int(original_exponent)
    while digits[-1] == 0:
        digits.pop()
        exponent += 1
    # Small whole numbers stay readable; huge exponents remain compact.
    if 0 < exponent <= 20:
        digits.extend([0] * exponent)
        exponent = 0
    return Decimal((sign, tuple(digits), exponent))


def canonicalize_decimals(value: Any) -> Any:
    """Normalize typed Decimal values in validated models and nested containers."""
    if isinstance(value, Decimal):
        return canonical_decimal(value)
    if isinstance(value, BaseModel):
        return value.model_copy(
            update={
                name: canonicalize_decimals(getattr(value, name))
                for name in type(value).model_fields
            }
        )
    if isinstance(value, dict):
        return {key: canonicalize_decimals(item) for key, item in value.items()}
    if isinstance(value, list):
        return [canonicalize_decimals(item) for item in value]
    if isinstance(value, tuple):
        return tuple(canonicalize_decimals(item) for item in value)
    return value
