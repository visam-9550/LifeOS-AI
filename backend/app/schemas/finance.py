"""Finance inputs/outputs shared by the finance tools and the REST API. Money is Decimal; currencies are never converted."""
from datetime import datetime
import re
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AliasChoices, AfterValidator, BaseModel, BeforeValidator, Field, field_validator, model_validator

from app.models.finance import Budget, SavingsGoal, Transaction
from app.schemas.planner import Ref, WhenStr, _lower
from app.utils.money import Currency, Fixed2, Money, MoneyBound, fmt


def _upper(value):
    return value.strip().upper() if isinstance(value, str) else value


UpperCurrency = Annotated[Currency, BeforeValidator(_upper)]
Category = Annotated[str, Field(min_length=1, max_length=60), AfterValidator(lambda v: " ".join(v.lower().split()))]
_CADENCE = {"day": "daily", "today": "daily", "this day": "daily", "week": "weekly", "this week": "weekly",
            "month": "monthly", "this month": "monthly", "current month": "monthly", "every month": "monthly", "each month": "monthly",
            "every week": "weekly", "each week": "weekly"}


def _cadence(value):
    """Budget and report periods: 'this month', 'Monthly', 'month', 'current_month', 'month to date' -> 'monthly'."""
    if not isinstance(value, str):
        return value
    key = " ".join(value.strip().lower().replace("_", " ").replace("-", " ").split())
    if key in _CADENCE:
        return _CADENCE[key]
    for word, cadence in (("month", "monthly"), ("week", "weekly"), ("daily", "daily"), ("today", "daily")):
        if word in key and not key.startswith("last") and not key.startswith("previous"):
            return cadence
    return key


Period = Annotated[Literal["weekly", "monthly"], BeforeValidator(_cadence)]
ReportPeriod = Annotated[Literal["daily", "weekly", "monthly"], BeforeValidator(_cadence)]
TxType = Annotated[Literal["income", "expense", "all"], BeforeValidator(_lower)]
TxStatus = Annotated[Literal["posted", "pending"], BeforeValidator(_lower)]


# ---------------------------------------------------------------- transactions
class TransactionIn(BaseModel):
    amount: Money
    currency: UpperCurrency
    category: Category | None = Field(default=None, description="Omit only if a description is given: the category is then "
                                                                "inferred, or the user is asked")
    subcategory: Category | None = None
    description: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=1000)
    date: WhenStr | None = Field(default=None, description="Date it happened (ISO-8601); today if omitted")
    status: TxStatus = "posted"
    allow_duplicate: bool = Field(default=False, description="True only if the user confirms this is a separate transaction "
                                                              "even though it looks like one already recorded")

    @model_validator(mode="after")
    def _category_or_description(self):
        if not self.category and not (self.description and self.description.strip()):
            raise ValueError("a category or a description is required so the transaction can be categorized")
        return self


class TransactionPatch(BaseModel):
    amount: Money | None = None
    currency: UpperCurrency | None = None
    category: Category | None = None
    subcategory: Category | None = None
    description: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=1000)
    date: WhenStr | None = None
    status: TxStatus | None = None

    @model_validator(mode="after")
    def _something_changes(self):
        if all(v is None for v in (self.amount, self.currency, self.category, self.subcategory, self.description,
                                   self.notes, self.date, self.status)):
            raise ValueError("nothing to update")
        return self


class TransactionUpdateIn(TransactionPatch):
    transaction: Ref = Field(description="REQUIRED. Words that identify the transaction to change (e.g. 'lunch', 'Netflix'), or its id")


class TransactionRefIn(BaseModel):
    transaction: Ref


class TransactionListIn(BaseModel):
    type: TxType = "all"
    category: Category | None = None
    from_date: WhenStr | None = None
    to_date: WhenStr | None = None
    min_amount: MoneyBound | None = None
    max_amount: MoneyBound | None = None
    q: str | None = Field(default=None, max_length=100, description="Words to find in the description or notes")
    status: TxStatus | None = None
    limit: int = Field(default=20, ge=1, le=200)

    @model_validator(mode="after")
    def _ordered_bounds(self):
        if self.min_amount is not None and self.max_amount is not None and self.min_amount > self.max_amount:
            raise ValueError("min_amount must not exceed max_amount")
        if self.from_date and self.to_date and self.from_date[:10] > self.to_date[:10]:
            raise ValueError("from_date must not be after to_date")
        return self


class TransactionItem(BaseModel):
    id: str
    type: Literal["income", "expense"]
    amount: Fixed2
    currency: str
    category: str
    subcategory: str | None = None
    category_source: str = "legacy"
    category_confidence: float = 1.0
    category_recognized: bool = True
    description: str | None = None
    notes: str | None = None
    date: str
    status: Literal["posted", "pending"] = "posted"
    display: str

    @classmethod
    def from_model(cls, t: Transaction) -> "TransactionItem":
        return cls(id=str(t.id), type=t.type, amount=t.amount, currency=t.currency, category=t.category,
                   subcategory=t.subcategory, category_source=t.category_source, category_confidence=t.category_confidence,
                   category_recognized=t.category_recognized, description=t.description, notes=t.notes, date=t.occurred_on, status=t.status,
                   display=fmt(t.amount, t.currency))


class TransactionDetail(TransactionItem):
    source: str  # manual | agent | api | import
    timezone: str
    revisions: int  # how many earlier versions are kept
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, t: Transaction) -> "TransactionDetail":
        base = TransactionItem.from_model(t).model_dump()
        return cls(**base, source=str(t.source.get("type", "unknown")), timezone=t.timezone, revisions=len(t.revisions),
                   created_at=t.created_at, updated_at=t.updated_at)


class CurrencyTotals(BaseModel):
    currency: str
    income: Fixed2
    expense: Fixed2


class TransactionListOut(BaseModel):
    items: list[TransactionItem]
    total: int
    totals: list[CurrencyTotals]  # over ALL matching records (not only the page), one entry per currency
    truncated: bool = False  # True if more matching records exist than could be scanned: totals are then incomplete


class TransactionDeletedOut(BaseModel):
    id: str
    display: str
    description: str | None = None


# ---------------------------------------------------------------- budgets
def _clean_thresholds(values: list[int]) -> list[int]:
    return sorted(set(values))


def _numbers_from_text(value):
    """The planner supplies every field as text, so '90' or '80, 100' must work as well as [80, 100]."""
    if isinstance(value, str):
        found = re.findall(r"\d+", value)
        return [int(n) for n in found] if found else value
    return value


Thresholds = Annotated[list[Annotated[int, Field(ge=1, le=200)]], BeforeValidator(_numbers_from_text),
                       Field(min_length=1, max_length=5), AfterValidator(_clean_thresholds)]


class BudgetIn(BaseModel):
    category: Category = Field(description="A category or subcategory, or 'overall' for all expenses combined")
    amount: Money
    currency: UpperCurrency
    period: Period = "monthly"
    alert_thresholds: Thresholds = Field(default=[80, 100], description="Percent-used levels that trigger a warning")


class BudgetPatch(BaseModel):
    """Only the limit, warning levels and active state can change; a different category/currency/period is a new budget."""
    amount: Money | None = None
    alert_thresholds: Thresholds | None = None
    active: bool | None = None

    @model_validator(mode="after")
    def _something_changes(self):
        if self.amount is None and self.alert_thresholds is None and self.active is None:
            raise ValueError("nothing to update")
        return self


class BudgetUpdateIn(BaseModel):
    """Chat input: which budget (category first, so the planner fills it), then what changes."""
    category: Category = Field(validation_alias=AliasChoices("category", "budget"),
                               description="REQUIRED. The category of the budget to change, as the user named it (e.g. groceries)")
    amount: Money | None = Field(default=None, description="The new limit, as a plain number (e.g. 15000)")
    period: Period = Field(default="monthly", description="weekly or monthly; leave out for monthly")
    currency: UpperCurrency | None = Field(default=None, description="Only if the user named one")
    alert_thresholds: Thresholds | None = Field(default=None, description="New warning levels in percent, only if the user asked")
    active: bool | None = Field(default=None, description="false to switch the budget off, true to switch it back on")

    @model_validator(mode="after")
    def _something_changes(self):
        if self.amount is None and self.alert_thresholds is None and self.active is None:
            raise ValueError("nothing to update")
        return self


class BudgetStatusIn(BaseModel):
    category: Category | None = None
    period: Period = "monthly"


class BudgetHistoryIn(BaseModel):
    category: Category
    currency: UpperCurrency | None = None
    period: Period = "monthly"
    periods: int = Field(default=6, ge=2, le=12, description="How many periods to compare, including the current one")


class BudgetItem(BaseModel):
    id: str
    category: str
    period: Literal["weekly", "monthly"]
    currency: str
    limit: Fixed2
    alert_thresholds: list[int] = Field(default_factory=lambda: [80, 100])
    active: bool = True
    display: str

    @classmethod
    def from_model(cls, b: Budget) -> "BudgetItem":
        return cls(id=str(b.id), category=b.category, period=b.period, currency=b.currency, limit=b.amount,
                   alert_thresholds=b.alert_thresholds, active=b.active,
                   display=f"{b.category} {b.period} budget {fmt(b.amount, b.currency)}")


class BudgetStatusItem(BaseModel):
    budget: BudgetItem
    spent: Fixed2
    remaining: Fixed2
    percent_used: int
    over_budget: bool
    alert_level: Literal["ok", "warning", "over"] = "ok"
    crossed_thresholds: list[int] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    transactions_counted: int = 0  # 0 means nothing was recorded in this period: not the same as having spent nothing
    truncated: bool = False  # more matching transactions existed than could be read: spent is then a lower bound
    period_start: str
    period_end: str


class BudgetStatusOut(BaseModel):
    items: list[BudgetStatusItem]
    note: str = "Spent counts only recorded, posted expenses in the same category and currency. A budget is a plan, not a transaction."


class BudgetPeriodItem(BaseModel):
    period_start: str
    period_end: str
    spent: Fixed2
    limit: Fixed2
    percent_used: int
    over_budget: bool
    transactions_counted: int
    in_progress: bool
    before_budget: bool = False  # the period ended before this budget was created: compared with today's limit, for context
    change_vs_previous_percent: int | None = None  # spending change against the period before; None without a baseline


class BudgetHistoryOut(BaseModel):
    budget: BudgetItem
    periods: list[BudgetPeriodItem]  # oldest first
    truncated: bool = False
    note: str = ("Every period is compared with the current limit. Periods before the budget existed are marked, and the "
                 "current period is still in progress.")


# ---------------------------------------------------------------- reports
class ReportIn(BaseModel):
    period: ReportPeriod = "monthly"
    category: Category | None = None
    currency: UpperCurrency | None = None


class CategoryShare(BaseModel):
    category: str
    amount: Fixed2
    percent: int


class CurrencyReport(BaseModel):
    currency: str
    income: Fixed2
    expense: Fixed2
    net: Fixed2
    by_category: list[CategoryShare]
    previous_expense: Fixed2
    change_percent: int | None = None  # vs the previous period; None if there was no earlier spending


class ReportOut(BaseModel):
    period: str
    start: str
    end: str
    currencies: list[CurrencyReport]
    note: str = "Based only on transactions you recorded. Nothing here is estimated or converted between currencies."


# ---------------------------------------------------------------- savings goals
GoalStatus = Annotated[Literal["active", "completed", "cancelled"], BeforeValidator(_lower)]


class SavingsGoalIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    target_amount: Money
    currency: UpperCurrency
    target_date: WhenStr | None = None
    saved_amount: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)] = Decimal("0")

    @field_validator("name")
    @classmethod
    def _clean(cls, value: str) -> str:
        return " ".join(value.split())


class SavingsGoalPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    target_amount: Money | None = None
    target_date: WhenStr | None = None
    clear_target_date: bool = False
    status: GoalStatus | None = None

    @model_validator(mode="after")
    def _something_changes(self):
        if all(v in (None, False) for v in (self.name, self.target_amount, self.target_date, self.clear_target_date, self.status)):
            raise ValueError("nothing to update")
        if self.target_date and self.clear_target_date:
            raise ValueError("give a target_date or clear it, not both")
        return self


class SavingsGoalUpdateIn(SavingsGoalPatch):
    goal: Ref


class ContributionIn(BaseModel):
    amount: Money
    date: WhenStr | None = Field(default=None, description="When it was set aside (ISO date); today if omitted")
    note: str | None = Field(default=None, max_length=200)


class ContributionToolIn(ContributionIn):
    goal: Ref


class SavingsListIn(BaseModel):
    include_completed: bool = False


class SavingsItem(BaseModel):
    id: str
    name: str
    currency: str
    target: Fixed2
    saved: Fixed2
    remaining: Fixed2
    percent: int
    target_date: str | None = None
    status: Literal["active", "completed", "cancelled"] = "active"
    contributions: int = 0
    days_left: int | None = None
    overdue: bool = False
    monthly_needed: Fixed2 | None = None  # remaining / months left, rounded UP so paying it actually reaches the target
    recent_monthly_average: Fixed2 | None = None  # contributions over the last 90 days / 3; None if none were ever recorded
    on_track: bool | None = None  # needs both a target date and a contribution history; otherwise unknown, not "no"
    notes: list[str] = Field(default_factory=list)


class SavingsListOut(BaseModel):
    items: list[SavingsItem]
    note: str = "Goals are tracking only: recording a contribution does not move any money."
