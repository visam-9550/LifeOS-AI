from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field

from app.schemas.planner import _lower

def _insight_period(value):
    """'this month', 'current_month', 'monthly' -> month; 'last month', 'previous_month' -> last_month (other wording is left to be rejected)."""
    if not isinstance(value, str):
        return value
    key = " ".join(value.strip().lower().replace("_", " ").replace("-", " ").split())
    if "month" in key:
        return "last_month" if key.startswith(("last", "previous", "past")) else "month"
    return _lower(value)


InsightPeriodName = Annotated[Literal["month", "last_month"], BeforeValidator(_insight_period)]


class InsightsIn(BaseModel):
    period: InsightPeriodName = "month"
    explain: bool = Field(default=False, description="Also write a short plain-language explanation (uses the AI model; "
                                                     "the numbers always come from the computed facts)")
    include_dismissed: bool = False


class InsightPeriod(BaseModel):
    label: str
    start: str
    end: str


class InsightOut(BaseModel):
    id: str
    type: str
    severity: Literal["info", "notice", "warning"]
    title: str
    summary: str  # written by code from the numbers below
    period: InsightPeriod
    currency: str | None = None
    supporting_data: dict[str, Any]  # the exact figures the insight is based on
    calculation: str  # how they were combined, in words
    limitations: list[str]  # what this insight does not know
    confidence: Literal["high", "medium", "low"]  # how much recorded data backs it
    explanation: str | None = None
    explanation_source: Literal["deterministic", "llm"] = "deterministic"
    dismissed: bool = False


class InsightsOut(BaseModel):
    period: InsightPeriod
    insights: list[InsightOut]
    notes: list[str]  # why some checks produced nothing (not enough data, nothing unusual, ...)
