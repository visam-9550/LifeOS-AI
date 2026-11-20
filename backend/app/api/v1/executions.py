from fastapi import APIRouter, Depends, Query

from app.dependencies.auth import current_user, get_container, rate_limit_by_user
from app.dependencies.container import Container
from app.models.user import User
from app.schemas.execution import ConfirmRequest, ExecutionOut, ExecutionPage, ExecutionState
from app.utils.ids import parse_object_id

router = APIRouter(prefix="/executions", tags=["executions"])


@router.get("", response_model=ExecutionPage)
async def list_executions(
    page: int = Query(1, ge=1, le=10_000), page_size: int = Query(20, ge=1, le=100),
    conversation_id: str | None = None, status: ExecutionState | None = None,
    user: User = Depends(current_user), container: Container = Depends(get_container),
) -> ExecutionPage:
    service = container.execution_service
    records, total = await service.list_page(
        user.id, page=page, page_size=page_size, state=status,
        conversation_id=parse_object_id(conversation_id) if conversation_id else None)
    return ExecutionPage(items=[await service.view(r) for r in records], total=total, page=page, page_size=page_size,
                         has_more=page * page_size < total)


@router.get("/{execution_id}", response_model=ExecutionOut)
async def get_execution(execution_id: str, user: User = Depends(current_user),
                        container: Container = Depends(get_container)) -> ExecutionOut:
    service = container.execution_service
    record = await service.refresh_confirmation(user.id, parse_object_id(execution_id))  # expires stale confirmations
    return await service.view(record)


@router.post("/{execution_id}/confirm", response_model=ExecutionOut, dependencies=[Depends(rate_limit_by_user("execution"))])
async def confirm_execution(execution_id: str, payload: ConfirmRequest, user: User = Depends(current_user),
                            container: Container = Depends(get_container)) -> ExecutionOut:
    """Approve exactly the plan the user was shown (`plan_hash`). The server, not the client, decides whether to run."""
    service = container.execution_service
    return await service.view(await service.confirm(user.id, parse_object_id(execution_id), payload.plan_hash))


@router.post("/{execution_id}/cancel", response_model=ExecutionOut, dependencies=[Depends(rate_limit_by_user("execution"))])
async def cancel_execution(execution_id: str, user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> ExecutionOut:
    service = container.execution_service
    return await service.view(await service.cancel(user.id, parse_object_id(execution_id)))
