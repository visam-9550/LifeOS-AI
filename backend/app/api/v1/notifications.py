"""The notification bell: list, mark read, delete. Only the signed-in user's notifications are ever visible."""
from fastapi import APIRouter, Depends, Query, Response

from app.core.errors import NotFoundError
from app.dependencies.auth import current_user, get_container
from app.dependencies.container import Container
from app.models.user import User
from app.services.notification_service import NotificationListOut
from app.utils.ids import parse_object_id

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationNotFound(NotFoundError):
    code, message = "notification_not_found", "Notification not found."


@router.get("", response_model=NotificationListOut)
async def list_notifications(limit: int = Query(30, ge=1, le=100), unread_only: bool = Query(False), user: User = Depends(current_user),
                             container: Container = Depends(get_container)) -> NotificationListOut:
    return await container.notifications.list(user.id, limit=limit, unread_only=unread_only)


@router.post("/{notification_id}/read", status_code=204)
async def mark_read(notification_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> Response:
    if not await container.notifications.mark_read(user.id, parse_object_id(notification_id)):
        raise NotificationNotFound()
    return Response(status_code=204)


@router.post("/read-all")
async def mark_all_read(user: User = Depends(current_user), container: Container = Depends(get_container)) -> dict:
    return {"marked": await container.notifications.mark_all_read(user.id)}


@router.delete("/{notification_id}", status_code=204)
async def delete_notification(notification_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> Response:
    if not await container.notifications.delete(user.id, parse_object_id(notification_id)):
        raise NotificationNotFound()
    return Response(status_code=204)
