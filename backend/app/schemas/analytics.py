"""Analytics inputs and outputs. Every number is computed by the backend from recorded, posted transactions.
Each response says what period and data it covers, so 'no data' is never presented as 'zero'."""
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, model_validator

from app.schemas.finance import Category, UpperCurrency
from app.schemas.planner import WhenStr, _lower
from app.utils.money import Fixed2

_PERIOD_ALIASES = {
    "today": "today", "day": "today", "daily": "today", "this day": "today",
    "week": "week", "this week": "week", "weekly": "week", "current week": "week",
    "last week": "last_week", "previous week": "last_week", "past week": "last_week",
    "month": "month", "this month": "month", "monthly": "month", "current month": "month",
    "last month": "last_month", "previous month": "last_month", "past month": "last_month",
    "year": "year", "this year": "year", "yearly": "year", "annual": "year", "current year": "year",
    "last year": "last_year", "previous year": "last_year", "past year": "last_year",
}


def _period(value):
    """'This month', 'last-month' and 'LAST_MONTH' all mean what they say; anything else is left for validation to reject."""
    if not isinstance(value, str):
        return value
    key = " ".join(value.strip().lower().replace("_", " ").replace("-", " ").split())
    return _PERIOD_ALIASES.get(key, value.strip().lower())


PeriodKind = Annotated[Literal["today", "week", "month", "last_week", "last_month", "year", "last_year", "custom"],
                       BeforeValidator(_period)]
FlowKind = Annotated[Literal["expense", "income"], BeforeValidator(_lower)]
MAX_CUSTOM_DAYS = 1830  # five years


class PeriodIn(BaseModel):
    period: PeriodKind = "month"
    from_date: WhenStr | None = Field(default=None, description="Start of a custom range (ISO date, user's timezone)")
    to_date: WhenStr | None = Field(default=None, description="End of a custom range, inclusive")

    @model_validator(mode="after")
    def _custom_range(self):
        if self.from_date or self.to_date:
            if not (self.from_date and self.to_date):
                raise ValueError("give both from_date and to_date for a custom range")
            start, end = date.fromisoformat(self.from_date[:10]), date.fromisoformat(self.to_date[:10])
            if start > end:
                raise ValueError("from_date must not be after to_date")
            if (end - start).days > MAX_CUSTOM_DAYS:
                raise ValueError("a custom range can span at most five years")
            self.period = "custom"
        elif self.period == "custom":
            raise ValueError("a custom period needs from_date and to_date")
        return self


class SummaryIn(PeriodIn):
    category: Category | None = Field(default=None, description="A category, subcategory or group such as 'food'")
    currency: UpperCurrency | None = None


class CategoriesIn(PeriodIn):
    type: FlowKind = "expense"
    currency: UpperCurrency | None = None


class TrendsIn(BaseModel):
    months: int = Field(default=6, ge=2, le=24, description="Number of months to show, ending with the current one")
    category: Category | None = None
    currency: UpperCurrency | None = None


class RecurringIn(BaseModel):
    type: FlowKind = "expense"
    lookback_months: int = Field(default=12, ge=3, le=24)
    min_occurrences: int = Field(default=3, ge=3, le=12)


# ---------------------------------------------------------------- shared pieces
class PeriodInfo(BaseModel):
    kind: str
    label: str
    start: str
    end: str
    in_progress: bool
    elapsed_days: int
    total_days: int


class Coverage(BaseModel):
    has_data: bool  # False = nothing was recorded for this query (which is NOT the same as spending nothing)
    transactions: int
    first_date: str | None = None
    last_date: str | None = None
    earliest_record: str | None = None  # the oldest transaction the user has recorded at all
    starts_before_first_record: bool = False
    pending_excluded: int = 0
    truncated: bool = False  # more transactions matched than could be read: totals are lower bounds


class CategoryAmount(BaseModel):
    category: str
    amount: Fixed2
    percent: int
    transactions: int


class Comparison(BaseModel):
    basis: Literal["full_period", "same_elapsed_days"]  # an in-progress period is compared with the same days of the last one
    previous_start: str
    previous_end: str
    income: Fixed2
    expense: Fixed2
    expense_change_percent: int | None = None  # None when the earlier period had nothing to compare against
    income_change_percent: int | None = None


class CurrencySummary(BaseModel):
    currency: str
    income: Fixed2
    expense: Fixed2
    net: Fixed2
    savings_rate_percent: Fixed2 | None = None  # needs recorded income in the period
    average_daily_expense: Fixed2
    transactions: int
    top_categories: list[CategoryAmount]
    comparison: Comparison | None = None


class SummaryOut(BaseModel):
    period: PeriodInfo
    included_categories: list[str] | None = None  # what a category filter such as 'food' covered
    currencies: list[CurrencySummary]
    coverage: Coverage
    notes: list[str]


# ---------------------------------------------------------------- trends
class TrendPoint(BaseModel):
    month: str  # YYYY-MM
    start: str
    end: str
    income: Fixed2
    expense: Fixed2
    net: Fixed2
    transactions: int
    in_progress: bool
    expense_change_percent: int | None = None


class CurrencyTrend(BaseModel):
    currency: str
    points: list[TrendPoint]  # oldest first; months without transactions are present with transactions = 0
    highest_expense_month: str | None = None


class TrendsOut(BaseModel):
    months: int
    currencies: list[CurrencyTrend]
    coverage: Coverage
    notes: list[str]


# ---------------------------------------------------------------- categories
class SubcategoryAmount(BaseModel):
    subcategory: str
    amount: Fixed2
    percent: int


class CategoryRow(BaseModel):
    category: str
    amount: Fixed2
    percent: int
    transactions: int
    subcategories: list[SubcategoryAmount] = Field(default_factory=list)


class CurrencyCategories(BaseModel):
    currency: str
    total: Fixed2
    rows: list[CategoryRow]


class CategoriesOut(BaseModel):
    period: PeriodInfo
    type: str
    currencies: list[CurrencyCategories]
    coverage: Coverage
    notes: list[str]


# ---------------------------------------------------------------- recurring
class RecurringItem(BaseModel):
    description: str
    currency: str
    frequency: Literal["weekly", "biweekly", "monthly", "quarterly", "yearly"]
    typical_amount: Fixed2  # the median payment
    monthly_equivalent: Fixed2  # typical_amount converted to a per-month figure
    occurrences: int
    last_date: str
    next_expected: str
    active: bool  # still recurring: the last payment is recent enough for its frequency
    amount_stable: bool  # every payment within 5% of the typical amount
    confidence: Literal["high", "medium", "low"]
    evidence: str  # the numbers the detection is based on, in words


class CurrencyRecurringTotal(BaseModel):
    currency: str
    monthly_total: Fixed2  # sum of monthly equivalents of ACTIVE recurring items
    active_items: int


class RecurringOut(BaseModel):
    type: str
    items: list[RecurringItem]
    totals: list[CurrencyRecurringTotal]
    coverage: Coverage
    notes: list[str]
