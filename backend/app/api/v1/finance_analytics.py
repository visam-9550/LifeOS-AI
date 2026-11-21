"""Read-only analytics over the user's recorded transactions (all numbers computed by the backend)."""
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response

from app.api.v1.finance import build
from app.dependencies.auth import current_user, get_container, rate_limit_by_user
from app.dependencies.container import Container
from app.models.user import User
from app.core.errors import NotFoundError
from app.schemas import analytics as a
from app.schemas import insights as ins
from app.utils.ids import parse_object_id

router = APIRouter(prefix="/finance/analytics", tags=["finance-analytics"])
PeriodName = Literal["today", "week", "month", "last_week", "last_month", "year", "last_year", "custom"]


@router.get("/summary", response_model=a.SummaryOut)
async def summary(period: PeriodName = "month", from_date: str | None = Query(None, max_length=32),
                  to_date: str | None = Query(None, max_length=32), category: str | None = Query(None, max_length=60),
                  currency: str | None = Query(None, max_length=3), user: User = Depends(current_user),
                  container: Container = Depends(get_container)) -> a.SummaryOut:
    spec = build(a.SummaryIn, period=period, from_date=from_date, to_date=to_date, category=category, currency=currency)
    return await container.analytics_service.summary(user.id, user.preferences.timezone, spec)


@router.get("/trends", response_model=a.TrendsOut)
async def trends(months: int = Query(6, ge=2, le=24), category: str | None = Query(None, max_length=60),
                 currency: str | None = Query(None, max_length=3), user: User = Depends(current_user),
                 container: Container = Depends(get_container)) -> a.TrendsOut:
    spec = build(a.TrendsIn, months=months, category=category, currency=currency)
    return await container.analytics_service.trends(user.id, user.preferences.timezone, spec)


@router.get("/categories", response_model=a.CategoriesOut)
async def categories(period: PeriodName = "month", from_date: str | None = Query(None, max_length=32),
                     to_date: str | None = Query(None, max_length=32), type: Literal["expense", "income"] = "expense",
                     currency: str | None = Query(None, max_length=3), user: User = Depends(current_user),
                     container: Container = Depends(get_container)) -> a.CategoriesOut:
    spec = build(a.CategoriesIn, period=period, from_date=from_date, to_date=to_date, type=type, currency=currency)
    return await container.analytics_service.categories(user.id, user.preferences.timezone, spec)


@router.get("/recurring", response_model=a.RecurringOut)
async def recurring(type: Literal["expense", "income"] = "expense", lookback_months: int = Query(12, ge=3, le=24),
                    min_occurrences: int = Query(3, ge=3, le=12), user: User = Depends(current_user),
                    container: Container = Depends(get_container)) -> a.RecurringOut:
    spec = build(a.RecurringIn, type=type, lookback_months=lookback_months, min_occurrences=min_occurrences)
    return await container.recurring_service.detect(user.id, user.preferences.timezone, spec)


@router.get("/insights", response_model=ins.InsightsOut, dependencies=[Depends(rate_limit_by_user("execution"))])
async def insights(period: Literal["month", "last_month"] = "month", explain: bool = False, include_dismissed: bool = False,
                   user: User = Depends(current_user), container: Container = Depends(get_container)) -> ins.InsightsOut:
    """Findings computed from your recorded data. `explain=true` adds a short AI-written explanation per insight (numbers
    in it are checked against the computed facts)."""
    spec = build(ins.InsightsIn, period=period, explain=explain, include_dismissed=include_dismissed)
    return await container.insights_service.generate(user.id, user.preferences.timezone, spec)


@router.post("/insights/{insight_id}/dismiss", status_code=204)
async def dismiss_insight(insight_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> Response:
    if not await container.insights_service.dismiss(user.id, parse_object_id(insight_id)):
        raise NotFoundError("Insight not found.")
    return Response(status_code=204)
