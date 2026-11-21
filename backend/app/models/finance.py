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
    subcategory: str | None = None
    # How the category was decided: user (stated/corrected by the user), learned (user's earlier correction), rule
    # (built-in keyword), llm (suggested and above the confidence threshold), legacy (stored before categorization existed).
    category_source: Literal["user", "learned", "rule", "llm", "default", "legacy"] = "legacy"
    category_confidence: float = 1.0
    category_recognized: bool = True  # False when the user typed a category that is not in the taxonomy (kept as typed)
    description: str | None = None  # exactly as the user/statement provided it (never rewritten by categorization)
    description_key: str = ""  # normalized form used for duplicate, recurring and rule matching
    notes: str | None = None
    occurred_on: str  # the user's local calendar date
    timezone: str = "UTC"  # the zone `occurred_on` was interpreted in
    status: Literal["posted", "pending"] = "posted"  # only posted transactions count in analytics and budgets
    source: dict[str, Any] = Field(default_factory=dict)  # {"type": manual|agent|api|import, conversation_id?, execution_id?, ...}
    import_key: str | None = None  # set for imported rows: unique per user, makes imports idempotent
    attachments: list[dict[str, Any]] = Field(default_factory=list)  # references to source statements, never file contents
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None  # soft delete: history is preserved
    revisions: list[dict[str, Any]] = Field(default_factory=list)  # snapshot of each prior state


class Budget(MongoModel):
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    category: str  # "overall" = all expense categories combined
    currency: str
    period: Literal["weekly", "monthly"]  # a budget repeats every period; there is nothing to renew
    amount: Money
    alert_thresholds: list[int] = Field(default_factory=lambda: [80, 100])  # percent used at which warnings start
    active: bool = True  # an inactive budget is kept but ignored by status and warnings
    effective_from: str | None = None  # first local date the budget applies to (start of the period it was created in)
    created_at: datetime
    updated_at: datetime


class SavingsGoal(MongoModel):
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    name: str
    currency: str
    target_amount: Money
    saved_amount: Amount  # what was already saved when the goal was created; contributions are added on top
    target_date: str | None = None
    status: Literal["active", "completed", "cancelled"] = "active"
    # Money the user says they set aside, newest last: {"amount": "500.00", "date": "2026-11-20", "note": str | None, "at": datetime}.
    # This is bookkeeping only: nothing here moves money.
    contributions: list[dict[str, Any]] = Field(default_factory=list)
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class UserCategory(MongoModel):
    """A user-defined category (top level) or subcategory (parent_slug set). Depth is limited to two levels."""
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    slug: str
    name: str
    kind: Literal["expense", "income", "both"] = "expense"
    parent_slug: str | None = None  # a system or user top-level category
    created_at: datetime
    updated_at: datetime


class CategoryRule(MongoModel):
    """A rule learned from a correction the user explicitly made. It only affects *future* categorization."""
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    pattern_key: str  # normalized description key the user corrected
    category: str
    subcategory: str | None = None
    hits: int = 1  # how many times the user confirmed this mapping
    created_at: datetime
    updated_at: datetime
