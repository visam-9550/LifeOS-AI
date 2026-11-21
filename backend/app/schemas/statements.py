from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, model_validator

from app.models.statements import Statement, StatementStatus
from app.schemas.finance import Category
from app.schemas.planner import WhenStr, _lower
from app.utils.money import Fixed2, Money

RowAction = Annotated[Literal["approve", "reject", "reset"], BeforeValidator(_lower)]
FlowType = Annotated[Literal["expense", "income"], BeforeValidator(_lower)]
RowStatus = Literal["pending", "invalid", "duplicate", "approved", "rejected", "imported", "rolled_back"]
MAX_UPDATES = 500


class RowCounts(BaseModel):
    total: int = 0
    pending: int = 0  # valid and waiting for a decision
    invalid: int = 0  # needs correcting before it can be approved
    duplicate: int = 0  # looks like a transaction already recorded
    approved: int = 0  # will be imported
    rejected: int = 0
    imported: int = 0
    rolled_back: int = 0
    needs_category: int = 0  # approving is blocked until a category is chosen


class StatementOut(BaseModel):
    id: str
    filename: str
    format: str
    size_bytes: int
    currency: str
    status: StatementStatus
    row_counts: RowCounts
    warnings: list[str]
    error: str | None = None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, s: Statement) -> "StatementOut":
        return cls(id=str(s.id), filename=s.filename, format=s.format, size_bytes=s.size_bytes, currency=s.currency, status=s.status,
                   row_counts=RowCounts(**s.row_counts), warnings=s.warnings, error=s.error, created_at=s.created_at,
                   updated_at=s.updated_at)


class StatementListOut(BaseModel):
    items: list[StatementOut]
    total: int
    page: int
    page_size: int
    has_more: bool


class StatementRowOut(BaseModel):
    index: int
    date: str | None
    description: str
    amount: Fixed2 | None
    type: Literal["expense", "income"] | None
    balance: Fixed2 | None = None
    currency: str
    category: str | None = None
    subcategory: str | None = None
    category_source: str | None = None
    category_confidence: float | None = None
    status: RowStatus
    duplicate_of: list[str] = Field(default_factory=list)  # ids of existing transactions this row resembles
    issues: list[str] = Field(default_factory=list)
    edited: bool = False
    transaction_id: str | None = None


class RowsPage(BaseModel):
    items: list[StatementRowOut]
    total: int
    page: int
    page_size: int
    has_more: bool


class RowUpdate(BaseModel):
    """One reviewed row: optional corrections, then an optional decision. Corrections un-approve a row unless approved again."""
    index: int = Field(ge=1)
    action: RowAction | None = None
    date: WhenStr | None = None
    description: str | None = Field(default=None, max_length=300)
    amount: Money | None = None
    type: FlowType | None = None
    category: Category | None = None
    subcategory: Category | None = None

    @model_validator(mode="after")
    def _does_something(self):
        if all(v is None for v in (self.action, self.date, self.description, self.amount, self.type, self.category, self.subcategory)):
            raise ValueError("an update needs an action or at least one corrected field")
        return self


class ReviewIn(BaseModel):
    updates: list[RowUpdate] = Field(default_factory=list, max_length=MAX_UPDATES)
    approve_all_valid: bool = Field(default=False, description="Approve every valid row that already has a category "
                                                                "(duplicates and invalid rows are never included)")

    @model_validator(mode="after")
    def _not_empty(self):
        if not self.updates and not self.approve_all_valid:
            raise ValueError("send at least one update, or approve_all_valid")
        return self


class RowError(BaseModel):
    index: int
    message: str


class ReviewOut(BaseModel):
    statement: StatementOut
    applied: int
    errors: list[RowError]  # updates that could not be applied; the others still were


class ImportOut(BaseModel):
    statement: StatementOut
    imported: int  # transactions created by this call
    already_imported: int  # rows that an earlier (interrupted) run had already imported
    skipped: dict[str, int]  # rows left out, by reason
    failed: int


class RollbackOut(BaseModel):
    statement: StatementOut
    rolled_back: int  # transactions removed from your records (kept as soft-deleted history)


class StatementListIn(BaseModel):
    limit: int = Field(default=10, ge=1, le=50)


class StatementRefIn(BaseModel):
    statement: str = Field(min_length=1, max_length=200, description="Statement id, or words from its file name")
