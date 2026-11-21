"""Exact money handling. Amounts are `Decimal` in Python and `Decimal128` in MongoDB: never floats, never silently converted."""
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any

from bson.decimal128 import Decimal128
from pydantic import AfterValidator, BeforeValidator, Field, PlainSerializer


def _coerce(value: Any) -> Any:
    if isinstance(value, Decimal128):
        return value.to_decimal()
    if isinstance(value, float):
        # JSON numbers arrive as floats. Use the shortest decimal text (500.5 -> Decimal("500.5")), never the binary
        # expansion; NaN/inf are rejected and more than 2 decimal places fail the field constraint.
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("amount must be a finite number")
        return Decimal(repr(value))
    return value


# Positive amount with at most 2 decimal places and 14 digits. Used by tool inputs, REST bodies and stored documents.
CENT = Decimal("0.01")


def _fixed2(value: Decimal) -> str:
    return format(value.quantize(CENT), "f")


Money = Annotated[Decimal, BeforeValidator(_coerce), Field(gt=0, max_digits=14, decimal_places=2),
                  AfterValidator(lambda v: v.quantize(CENT))]
# A non-negative amount used as a search bound (0 allowed).
MoneyBound = Annotated[Decimal, BeforeValidator(_coerce), Field(ge=0, max_digits=14, decimal_places=2)]
# JSON representation of any amount in a response: a string with exactly 2 decimals ("500.00"), never a float.
Fixed2 = Annotated[Decimal, BeforeValidator(_coerce), PlainSerializer(_fixed2, return_type=str)]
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
