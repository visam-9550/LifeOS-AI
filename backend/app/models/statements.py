"""Statement documents. `status` on the statement is the single state machine; the job document only holds the parsed rows.

    uploaded -> extracted -> in_review -> importing -> imported
                    \\____________________\\-> import_failed (resumable) ;  imported | import_failed -> rolled_back ;  failed (unreadable)
"""
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.models.base import MongoModel, PyObjectId

StatementStatus = Literal["uploaded", "extracted", "in_review", "importing", "imported", "import_failed", "rolled_back", "failed"]


class Statement(MongoModel):
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    filename: str  # sanitized display name; never used as a path
    format: str
    size_bytes: int
    sha256: str  # of the stored bytes: identifies a re-upload of the same file
    encoding: str
    storage_key: str  # server-generated key in the private file store
    currency: str  # the statement's currency, applied to every row (CSV exports rarely carry one)
    status: StatementStatus = "uploaded"
    parser: str | None = None
    row_counts: dict[str, int] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)  # assumptions the parser made (date order, amount signs, ...)
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class ImportJob(MongoModel):
    """The rows extracted from one statement, keyed by row number so single rows can be updated atomically."""
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    statement_id: PyObjectId
    rows: dict[str, dict[str, Any]] = Field(default_factory=dict)
    row_count: int = 0
    created_at: datetime
    updated_at: datetime
