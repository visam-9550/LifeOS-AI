"""Research: ask a question (searched live on the web, answered with citations), compare options, read a link, and the saved research history.
Every route is scoped to the signed-in user; running research is rate limited per user because each run makes several paid search calls."""
from bson import ObjectId
from fastapi import APIRouter, Depends, Query, Response

from app.core.errors import ResearchNotConfiguredError
from app.dependencies.auth import current_user, get_container, rate_limit_by_user
from app.dependencies.container import Container
from app.models.user import User
from app.schemas import research as r
from app.services.research_service import ResearchService, local_today
from app.utils.time import utcnow

router = APIRouter(prefix="/research", tags=["research"])


def _svc(container: Container) -> ResearchService:
    if container.research is None:
        raise ResearchNotConfiguredError()
    return container.research


def _today(user: User) -> str:
    return local_today(utcnow(), user.preferences.timezone)


@router.get("/status", response_model=r.ResearchStatusOut)
async def status(user: User = Depends(current_user), container: Container = Depends(get_container)) -> r.ResearchStatusOut:
    return _svc(container).status()


@router.post("", response_model=r.ReportOut, status_code=201, dependencies=[Depends(rate_limit_by_user("research"))])
async def research(payload: r.ResearchIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> r.ReportOut:
    return await _svc(container).research(user.id, payload, today=_today(user))


@router.post("/compare", response_model=r.ReportOut, status_code=201, dependencies=[Depends(rate_limit_by_user("research"))])
async def compare(payload: r.CompareIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> r.ReportOut:
    return await _svc(container).compare(user.id, payload, today=_today(user))


@router.post("/read", response_model=r.ReportOut, status_code=201, dependencies=[Depends(rate_limit_by_user("research"))])
async def read(payload: r.ReadPageIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> r.ReportOut:
    return await _svc(container).read_page(user.id, payload, today=_today(user))


@router.get("/reports", response_model=r.ReportListOut)
async def list_reports(q: str | None = Query(None, max_length=200), limit: int = Query(30, ge=1, le=100), user: User = Depends(current_user),
                       container: Container = Depends(get_container)) -> r.ReportListOut:
    return await _svc(container).list_reports(user.id, q, limit)


@router.get("/reports/{report_id}", response_model=r.ReportOut)
async def get_report(report_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> r.ReportOut:
    return await _svc(container).get_report(user.id, _id(report_id))


@router.delete("/reports/{report_id}", status_code=204)
async def delete_report(report_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> Response:
    await _svc(container).delete_report(user.id, _id(report_id))
    return Response(status_code=204)


def _id(value: str) -> str:
    """Only real ids reach the service here (the chat tools also accept titles); anything else is simply not found."""
    from app.core.errors import RecordNotFoundError
    if not ObjectId.is_valid(value):
        raise RecordNotFoundError("That research report was not found.")
    return value
