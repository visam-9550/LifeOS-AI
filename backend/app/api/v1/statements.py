"""Statement upload, review and import. Approval and import are deliberate user actions here: the agent can only describe
statements, never approve or import them."""
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from pydantic import BaseModel

from app.api.v1.finance import build
from app.dependencies.auth import current_user, get_container, rate_limit_by_user
from app.dependencies.container import Container
from app.models.user import User
from app.schemas import statements as s
from app.schemas.finance import UpperCurrency
from app.utils.ids import parse_object_id

router = APIRouter(prefix="/finance/statements", tags=["statements"])
heavy = [Depends(rate_limit_by_user("execution"))]  # upload / extract / import are the expensive operations


class UploadForm(BaseModel):
    currency: UpperCurrency


@router.post("", response_model=s.StatementOut, status_code=201, dependencies=heavy)
async def upload_statement(file: UploadFile = File(...), currency: str = Form(..., max_length=3), user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> s.StatementOut:
    """Multipart upload of a CSV statement. `currency` (e.g. INR) applies to every row."""
    form = build(UploadForm, currency=currency)
    data = await file.read(container.settings.statement_max_bytes + 1)  # never read more than one byte past the limit
    statement = await container.statement_service.upload(user.id, file.filename, file.content_type, data, form.currency)
    return s.StatementOut.from_model(statement)


@router.get("", response_model=s.StatementListOut)
async def list_statements(page: int = Query(1, ge=1, le=10_000), page_size: int = Query(20, ge=1, le=100),
                          user: User = Depends(current_user), container: Container = Depends(get_container)) -> s.StatementListOut:
    items, total = await container.statement_service.list_page(user.id, page=page, page_size=page_size)
    return s.StatementListOut(items=[s.StatementOut.from_model(x) for x in items], total=total, page=page, page_size=page_size,
                              has_more=page * page_size < total)


@router.get("/{statement_id}", response_model=s.StatementOut)
async def get_statement(statement_id: str, user: User = Depends(current_user),
                        container: Container = Depends(get_container)) -> s.StatementOut:
    return s.StatementOut.from_model(await container.statement_service.get(user.id, parse_object_id(statement_id)))


@router.get("/{statement_id}/rows", response_model=s.RowsPage)
async def statement_rows(statement_id: str, status: Literal["pending", "invalid", "duplicate", "approved", "rejected", "imported",
                                                           "rolled_back"] | None = None,
                         page: int = Query(1, ge=1, le=10_000), page_size: int = Query(50, ge=1, le=200),
                         user: User = Depends(current_user), container: Container = Depends(get_container)) -> s.RowsPage:
    return await container.statement_service.rows(user.id, parse_object_id(statement_id), status=status, page=page, page_size=page_size)


@router.post("/{statement_id}/extract", response_model=s.StatementOut, dependencies=heavy)
async def extract_statement(statement_id: str, user: User = Depends(current_user),
                            container: Container = Depends(get_container)) -> s.StatementOut:
    statement = await container.statement_service.extract(user.id, user.preferences.timezone, parse_object_id(statement_id))
    return s.StatementOut.from_model(statement)


@router.post("/{statement_id}/review", response_model=s.ReviewOut)
async def review_statement(statement_id: str, payload: s.ReviewIn, user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> s.ReviewOut:
    statement, applied, errors = await container.statement_service.review(
        user.id, user.preferences.timezone, parse_object_id(statement_id), payload)
    return s.ReviewOut(statement=s.StatementOut.from_model(statement), applied=applied, errors=errors)


@router.post("/{statement_id}/import", response_model=s.ImportOut, dependencies=heavy)
async def import_statement(statement_id: str, user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> s.ImportOut:
    """Imports only the rows you approved. Safe to repeat: rows are never imported twice."""
    result = await container.statement_service.import_rows(user.id, user.preferences.timezone, parse_object_id(statement_id))
    return s.ImportOut(statement=s.StatementOut.from_model(result.statement), imported=result.imported,
                       already_imported=result.already_imported, skipped=result.skipped, failed=result.failed)


@router.post("/{statement_id}/rollback", response_model=s.RollbackOut)
async def rollback_statement(statement_id: str, user: User = Depends(current_user),
                             container: Container = Depends(get_container)) -> s.RollbackOut:
    statement, removed = await container.statement_service.rollback(user.id, parse_object_id(statement_id))
    return s.RollbackOut(statement=s.StatementOut.from_model(statement), rolled_back=removed)


@router.delete("/{statement_id}", status_code=204)
async def delete_statement(statement_id: str, user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> Response:
    await container.statement_service.delete(user.id, parse_object_id(statement_id))
    return Response(status_code=204)
