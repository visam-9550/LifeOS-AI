"""Finance inputs/outputs shared by the finance tools and the REST API. Money is Decimal; currencies are never converted."""
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, field_validator, model_validator

from app.models.finance import Budget, SavingsGoal, Transaction
from app.schemas.planner import Ref, WhenStr, _lower
from app.utils.money import Currency, Fixed2, Money, MoneyBound, fmt


def _upper(value):
    return value.strip().upper() if isinstance(value, str) else value


UpperCurrency = Annotated[Currency, BeforeValidator(_upper)]
Category = Annotated[str, Field(min_length=1, max_length=60), AfterValidator(lambda v: " ".join(v.lower().split()))]
Period = Annotated[Literal["weekly", "monthly"], BeforeValidator(_lower)]
ReportPeriod = Annotated[Literal["daily", "weekly", "monthly"], BeforeValidator(_lower)]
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
    transaction: Ref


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
    limit: int = Field(default=20, ge=1, le=50)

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
class BudgetIn(BaseModel):
    category: Category
    amount: Money
    currency: UpperCurrency
    period: Period = "monthly"


class BudgetUpdateIn(BaseModel):
    category: Category
    amount: Money
    currency: UpperCurrency | None = None
    period: Period = "monthly"


class BudgetStatusIn(BaseModel):
    category: Category | None = None
    period: Period = "monthly"


class BudgetItem(BaseModel):
    id: str
    category: str
    period: Literal["weekly", "monthly"]
    currency: str
    limit: Fixed2
    display: str

    @classmethod
    def from_model(cls, b: Budget) -> "BudgetItem":
        return cls(id=str(b.id), category=b.category, period=b.period, currency=b.currency, limit=b.amount,
                   display=f"{b.category} {b.period} budget {fmt(b.amount, b.currency)}")


class BudgetStatusItem(BaseModel):
    budget: BudgetItem
    spent: Fixed2
    remaining: Fixed2
    percent_used: int
    over_budget: bool
    period_start: str
    period_end: str


class BudgetStatusOut(BaseModel):
    items: list[BudgetStatusItem]
    note: str = "Spent counts only recorded expenses in the same category and currency. A budget is a plan, not a transaction."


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


class SavingsItem(BaseModel):
    id: str
    name: str
    currency: str
    target: Fixed2
    saved: Fixed2
    remaining: Fixed2
    percent: int
    target_date: str | None = None

    @classmethod
    def from_model(cls, g: SavingsGoal) -> "SavingsItem":
        remaining = max(g.target_amount - g.saved_amount, Decimal("0"))
        return cls(id=str(g.id), name=g.name, currency=g.currency, target=g.target_amount, saved=g.saved_amount,
                   remaining=remaining, percent=int(min(g.saved_amount / g.target_amount * 100, Decimal(100))),
                   target_date=g.target_date)


class SavingsListOut(BaseModel):
    items: list[SavingsItem]


class SavingsListIn(BaseModel):
    pass

