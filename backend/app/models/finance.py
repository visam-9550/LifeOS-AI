"""Finance documents. Amounts are exact Decimals (stored as MongoDB Decimal128); dates are the user's local calendar
dates as ISO strings ("2026-11-20"), which sort and range-query correctly and never shift with time zones."""
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.models.base import MongoModel, PyObjectId
from app.utils.money import Amount, Money


class Transaction(MongoModel):
    """A *recorded* income or expense. Budgets and goals are plans and live in separate collections."""
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    type: Literal["income", "expense"]
    amount: Money
    currency: str
    category: str
    description: str | None = None
    occurred_on: str
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None  # soft delete: history is preserved
    revisions: list[dict[str, Any]] = Field(default_factory=list)  # snapshot of each prior state


class Budget(MongoModel):
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    category: str  # "overall" = all expense categories combined
    currency: str
    period: Literal["weekly", "monthly"]
    amount: Money
    created_at: datetime
    updated_at: datetime


class SavingsGoal(MongoModel):
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    name: str
    currency: str
    target_amount: Money
    saved_amount: Amount
    target_date: str | None = None
    created_at: datetime
    updated_at: datetime
