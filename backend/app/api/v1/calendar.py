"""Google Calendar: connection, calendars, events and availability. Every route is scoped to the signed-in user (and CSRF-protected when it changes
anything, through `current_user`). Connecting reuses the Google sign-in of the Email module (same callback), adding Calendar permission."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Response

from app.core.errors import ToolValidationError
from app.dependencies.auth import current_user, get_container
from app.dependencies.container import Container
from app.models.user import User
from app.schemas import calendar as c

router = APIRouter(prefix="/calendar", tags=["calendar"])


def _when(value: str, name: str) -> str:
    try:
        return c.validate_when(value)
    except ValueError as exc:
        raise ToolValidationError(f"{name}: {exc}") from None


@router.get("/status", response_model=c.CalendarStatusOut)
async def status(user: User = Depends(current_user), container: Container = Depends(get_container)) -> c.CalendarStatusOut:
    return await container.calendar.status(user.id)


@router.get("/oauth/authorize", response_model=c.AuthorizeOut)
async def authorize(access: Literal["read", "read_write"] = Query("read_write"), account: str | None = Query(None, max_length=200),
                    return_to: str | None = Query(None, max_length=200), user: User = Depends(current_user),
                    container: Container = Depends(get_container)) -> c.AuthorizeOut:
    """Starts the Google sign-in that adds Calendar to the user's Google connection. Google redirects back to the Email OAuth callback, which then
    returns the browser to `return_to` (default /calendar)."""
    return c.AuthorizeOut(authorization_url=await container.calendar.authorize(user.id, access=access, account=account, return_to=return_to))


@router.delete("/connection", status_code=204)
async def disconnect(user: User = Depends(current_user), container: Container = Depends(get_container)) -> Response:
    await container.calendar.disconnect(user.id)
    return Response(status_code=204)


@router.get("/calendars", response_model=list[c.CalendarOut])
async def calendars(refresh: bool = Query(False), user: User = Depends(current_user), container: Container = Depends(get_container)) -> list[c.CalendarOut]:
    return await container.calendar.list_calendars(user.id, fresh=refresh)


@router.get("/events", response_model=c.EventListOut)
async def events(start: str = Query(..., max_length=40, description="ISO date or date-time (user's timezone)"),
                 end: str | None = Query(None, max_length=40, description="Exclusive end; default: one day after start"),
                 calendar_id: list[str] | None = Query(None), q: str | None = Query(None, max_length=200),
                 user: User = Depends(current_user), container: Container = Depends(get_container)) -> c.EventListOut:
    start = _when(start, "start")
    end = _when(end, "end") if end else None
    return await container.calendar.events(user.id, start, end, calendar_ids=calendar_id, query=q or None)


@router.get("/events/{calendar_id}/{event_id}", response_model=c.EventOut)
async def get_event(calendar_id: str, event_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> c.EventOut:
    return await container.calendar.get_event(user.id, calendar_id, event_id)


@router.post("/events", response_model=c.EventOut, status_code=201)
async def create_event(body: c.EventCreateIn, idempotency_key: str | None = Header(None, max_length=100), user: User = Depends(current_user),
                       container: Container = Depends(get_container)) -> c.EventOut:
    """`Idempotency-Key` (optional): sending the same request again (a retry or a double click) never creates a second event."""
    return await container.calendar.create_event(user.id, body, idempotency_key=f"rest:{idempotency_key or uuid.uuid4().hex}")


@router.patch("/events/{calendar_id}/{event_id}", response_model=c.EventOut)
async def update_event(calendar_id: str, event_id: str, body: c.EventUpdateIn, user: User = Depends(current_user),
                       container: Container = Depends(get_container)) -> c.EventOut:
    return await container.calendar.update_event(user.id, calendar_id, event_id, body)


@router.delete("/events/{calendar_id}/{event_id}", response_model=c.DeletedEventOut)
async def delete_event(calendar_id: str, event_id: str, notify_attendees: bool = Query(True), user: User = Depends(current_user),
                       container: Container = Depends(get_container)) -> c.DeletedEventOut:
    return await container.calendar.delete_event(user.id, calendar_id, event_id, notify=notify_attendees)


@router.post("/availability", response_model=c.AvailabilityOut)
async def availability(body: c.AvailabilityIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> c.AvailabilityOut:
    return await container.calendar.availability(user.id, body)
