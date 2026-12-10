"""Direct access to the user's recorded finances. Same schemas and service as the finance agent's tools."""
from typing import Literal, TypeVar

from fastapi import APIRouter, Depends, Query, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError

from app.core.errors import NotFoundError
from app.dependencies.auth import current_user, get_container
from app.dependencies.container import Container
from app.models.user import User
from app.schemas import categories as cat
from app.schemas import finance as f
from app.services.goal_service import goal_view
from app.utils.ids import parse_object_id
from app.utils.periods import local_today

router = APIRouter(prefix="/finance", tags=["finance"])
M = TypeVar("M", bound=BaseModel)


def build(model: type[M], **fields) -> M:
    """Build a request model from query parameters; invalid values become a normal 422 (never a 500)."""
    try:
        return model(**fields)
    except ValidationError as exc:
        raise RequestValidationError([{**e, "loc": ("query", *e["loc"])} for e in exc.errors()]) from exc


class TransactionNotFound(NotFoundError):
    code, message = "transaction_not_found", "Transaction not found."


@router.post("/transactions", response_model=f.TransactionItem, status_code=201)
async def create_transaction(payload: f.TransactionIn, kind: Literal["expense", "income"] = "expense",
                             user: User = Depends(current_user), container: Container = Depends(get_container)) -> f.TransactionItem:
    created = await container.finance_service.record(user.id, user.preferences.timezone, kind, payload, source={"type": "api"})
    return f.TransactionItem.from_model(created)


@router.get("/transactions", response_model=f.TransactionListOut)
async def list_transactions(type: Literal["income", "expense", "all"] = "all", category: str | None = Query(None, max_length=60),
                            from_date: str | None = Query(None, max_length=32), to_date: str | None = Query(None, max_length=32),
                            min_amount: str | None = Query(None, max_length=20), max_amount: str | None = Query(None, max_length=20),
                            q: str | None = Query(None, max_length=100), status: Literal["posted", "pending"] | None = None,
                            limit: int = Query(20, ge=1, le=200), user: User = Depends(current_user),
                            container: Container = Depends(get_container)) -> f.TransactionListOut:
    query = build(f.TransactionListIn, type=type, category=category, from_date=from_date, to_date=to_date, min_amount=min_amount,
                                max_amount=max_amount, q=q, status=status, limit=limit)
    items, total, totals, truncated = await container.finance_service.list_transactions(user.id, query)
    return f.TransactionListOut(items=[f.TransactionItem.from_model(t) for t in items], total=total, totals=totals,
                                truncated=truncated)


@router.get("/transactions/{transaction_id}", response_model=f.TransactionDetail)
async def get_transaction(transaction_id: str, user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> f.TransactionDetail:
    found = await container.finance_service.get_transaction(user.id, parse_object_id(transaction_id))
    if not found:
        raise TransactionNotFound()
    return f.TransactionDetail.from_model(found)


@router.patch("/transactions/{transaction_id}", response_model=f.TransactionItem)
async def update_transaction(transaction_id: str, payload: f.TransactionPatch, user: User = Depends(current_user),
                             container: Container = Depends(get_container)) -> f.TransactionItem:
    oid = parse_object_id(transaction_id)
    if not await container.finance_service.get_transaction(user.id, oid):
        raise TransactionNotFound()
    return f.TransactionItem.from_model(
        await container.finance_service.update_transaction_by_id(user.id, user.preferences.timezone, oid, payload))


@router.delete("/transactions/{transaction_id}", status_code=204)
async def delete_transaction(transaction_id: str, user: User = Depends(current_user),
                             container: Container = Depends(get_container)) -> Response:
    if not await container.finance_service.delete_transaction_by_id(user.id, parse_object_id(transaction_id)):
        raise TransactionNotFound()
    return Response(status_code=204)


@router.post("/budgets", response_model=f.BudgetItem, status_code=201)
async def create_budget(payload: f.BudgetIn, user: User = Depends(current_user),
                        container: Container = Depends(get_container)) -> f.BudgetItem:
    return f.BudgetItem.from_model(await container.budget_service.create(user.id, user.preferences.timezone, payload))


@router.get("/budgets", response_model=f.BudgetStatusOut)
async def budget_status(period: Literal["weekly", "monthly"] = "monthly", category: str | None = Query(None, max_length=60),
                        include_inactive: bool = False, user: User = Depends(current_user),
                        container: Container = Depends(get_container)) -> f.BudgetStatusOut:
    query = build(f.BudgetStatusIn, category=category, period=period)
    items = await container.budget_service.status(user.id, user.preferences.timezone, query, include_inactive=include_inactive)
    return f.BudgetStatusOut(items=items)


class BudgetNotFound(NotFoundError):
    code, message = "budget_not_found", "Budget not found."


@router.patch("/budgets/{budget_id}", response_model=f.BudgetItem)
async def update_budget(budget_id: str, payload: f.BudgetPatch, user: User = Depends(current_user),
                        container: Container = Depends(get_container)) -> f.BudgetItem:
    oid = parse_object_id(budget_id)
    if not await container.budget_service.get(user.id, oid):
        raise BudgetNotFound()
    return f.BudgetItem.from_model(await container.budget_service.update_by_id(user.id, oid, payload))


@router.get("/budgets/{budget_id}/history", response_model=f.BudgetHistoryOut)
async def budget_history(budget_id: str, periods: int = Query(6, ge=2, le=12), user: User = Depends(current_user),
                         container: Container = Depends(get_container)) -> f.BudgetHistoryOut:
    budget = await container.budget_service.get(user.id, parse_object_id(budget_id))
    if not budget:
        raise BudgetNotFound()
    return await container.budget_service.history_for(user.id, user.preferences.timezone, budget, periods)


@router.get("/reports", response_model=f.ReportOut)
async def report(period: Literal["daily", "weekly", "monthly"] = "monthly", category: str | None = Query(None, max_length=60),
                 currency: str | None = Query(None, min_length=3, max_length=3), user: User = Depends(current_user),
                 container: Container = Depends(get_container)) -> f.ReportOut:
    query = build(f.ReportIn, period=period, category=category, currency=currency)
    return await container.finance_service.report(user.id, user.preferences.timezone, query)


# ---------------------------------------------------------------- categories (specific paths are declared before /{slug})
@router.get("/categories", response_model=cat.CategoryListOut)
async def list_categories(kind: Literal["expense", "income", "both"] | None = None, user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> cat.CategoryListOut:
    return cat.CategoryListOut(items=await container.categorization_service.list_categories(user.id, kind))


@router.post("/categories", response_model=cat.CategoryItem, status_code=201)
async def create_category(payload: cat.CategoryCreateIn, user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> cat.CategoryItem:
    created = await container.categorization_service.create_category(user.id, payload)
    return cat.CategoryItem(slug=created.slug, name=created.name, kind=created.kind, parent_slug=created.parent_slug, system=False)


@router.get("/categories/suggest", response_model=cat.SuggestionOut)
async def suggest_category(description: str = Query(..., min_length=1, max_length=300),
                           type: Literal["expense", "income"] = "expense", user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> cat.SuggestionOut:
    """What the categorizer would choose for a description. Nothing is saved."""
    return await container.categorization_service.suggestion_view(user.id, description, type)


@router.get("/categories/rules", response_model=cat.RuleListOut)
async def list_rules(user: User = Depends(current_user), container: Container = Depends(get_container)) -> cat.RuleListOut:
    """Rules learned from your own corrections (they only affect future transactions)."""
    return cat.RuleListOut(items=await container.categorization_service.list_rules(user.id))


@router.delete("/categories/rules/{rule_id}", status_code=204)
async def delete_rule(rule_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> Response:
    if not await container.categorization_service.delete_rule(user.id, parse_object_id(rule_id)):
        raise NotFoundError("Rule not found.")
    return Response(status_code=204)


@router.patch("/categories/{slug}", response_model=cat.CategoryItem)
async def rename_category(slug: str, payload: cat.CategoryRenameIn, user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> cat.CategoryItem:
    renamed = await container.categorization_service.rename_category(user.id, slug, payload.name)
    return cat.CategoryItem(slug=renamed.slug, name=renamed.name, kind=renamed.kind, parent_slug=renamed.parent_slug, system=False)


@router.delete("/categories/{slug}", status_code=204)
async def delete_category(slug: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> Response:
    await container.categorization_service.delete_category(user.id, slug)
    return Response(status_code=204)


# ---------------------------------------------------------------- savings goals (tracking only: nothing here moves money)
class GoalNotFound(NotFoundError):
    code, message = "goal_not_found", "Savings goal not found."


@router.post("/goals", response_model=f.SavingsItem, status_code=201)
async def create_goal(payload: f.SavingsGoalIn, user: User = Depends(current_user),
                      container: Container = Depends(get_container)) -> f.SavingsItem:
    return goal_view(await container.goal_service.create(user.id, payload), local_today(user.preferences.timezone))


@router.get("/goals", response_model=f.SavingsListOut)
async def list_goals(include_completed: bool = False, user: User = Depends(current_user),
                     container: Container = Depends(get_container)) -> f.SavingsListOut:
    today = local_today(user.preferences.timezone)
    goals = await container.goal_service.list_goals(user.id, include_completed=include_completed)
    return f.SavingsListOut(items=[goal_view(g, today) for g in goals])


@router.patch("/goals/{goal_id}", response_model=f.SavingsItem)
async def update_goal(goal_id: str, payload: f.SavingsGoalPatch, user: User = Depends(current_user),
                      container: Container = Depends(get_container)) -> f.SavingsItem:
    oid = parse_object_id(goal_id)
    if not await container.goal_service.get(user.id, oid):
        raise GoalNotFound()
    return goal_view(await container.goal_service.update(user.id, oid, payload), local_today(user.preferences.timezone))


@router.post("/goals/{goal_id}/contributions", response_model=f.SavingsItem, status_code=201)
async def add_contribution(goal_id: str, payload: f.ContributionIn, user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> f.SavingsItem:
    goal = await container.goal_service.get(user.id, parse_object_id(goal_id))
    if not goal:
        raise GoalNotFound()
    updated, _ = await container.goal_service.contribute_to(user.id, user.preferences.timezone, goal, payload)
    return goal_view(updated, local_today(user.preferences.timezone))
