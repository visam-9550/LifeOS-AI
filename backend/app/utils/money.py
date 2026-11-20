"""Exact money handling. Amounts are `Decimal` in Python and `Decimal128` in MongoDB: never floats, never silently converted."""
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any

from bson.decimal128 import Decimal128
from pydantic import BeforeValidator, Field


def _coerce(value: Any) -> Any:
    if isinstance(value, Decimal128):
        return value.to_decimal()
    if isinstance(value, float):  # floats carry binary rounding error: refuse them at the boundary
        raise ValueError("amounts must not be floats")
    return value


# Positive amount with at most 2 decimal places and 14 digits. Used by tool inputs, REST bodies and stored documents.
Money = Annotated[Decimal, BeforeValidator(_coerce), Field(gt=0, max_digits=14, decimal_places=2)]
# Stored/aggregated value that may legitimately be zero or negative (e.g. remaining budget).
Amount = Annotated[Decimal, BeforeValidator(_coerce)]
Currency = Annotated[str, Field(pattern=r"^[A-Za-z]{3}$", description="ISO-4217 code such as INR or USD")]


def to_db(value: Decimal) -> Decimal128:
    return Decimal128(value)


def from_db(value: Any) -> Decimal:
    if isinstance(value, Decimal128):
        return value.to_decimal()
    try:
        return Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid stored amount") from exc


def fmt(value: Decimal, currency: str) -> str:
    return f"{currency.upper()} {value:,.2f}"
