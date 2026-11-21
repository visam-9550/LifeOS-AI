"""Direct access to the user's recorded finances. Same schemas and service as the finance agent's tools."""
from typing import Literal, TypeVar

from fastapi import APIRouter, Depends, Query, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError

from app.core.errors import NotFoundError
from app.dependencies.auth import current_user, get_container
from app.dependencies.container import Container
from app.models.user import User
from app.schemas import finance as f
from app.utils.ids import parse_object_id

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
                            limit: int = Query(20, ge=1, le=50), user: User = Depends(current_user),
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
    return f.BudgetItem.from_model(await container.finance_service.create_budget(user.id, payload))


@router.get("/budgets", response_model=f.BudgetStatusOut)
async def budget_status(period: Literal["weekly", "monthly"] = "monthly", category: str | None = Query(None, max_length=60),
                        user: User = Depends(current_user), container: Container = Depends(get_container)) -> f.BudgetStatusOut:
    query = build(f.BudgetStatusIn, category=category, period=period)
    return f.BudgetStatusOut(items=await container.finance_service.budget_status(user.id, user.preferences.timezone, query))


@router.get("/reports", response_model=f.ReportOut)
async def report(period: Literal["daily", "weekly", "monthly"] = "monthly", category: str | None = Query(None, max_length=60),
                 currency: str | None = Query(None, min_length=3, max_length=3), user: User = Depends(current_user),
                 container: Container = Depends(get_container)) -> f.ReportOut:
    query = build(f.ReportIn, period=period, category=category, currency=currency)
    return await container.finance_service.report(user.id, user.preferences.timezone, query)
