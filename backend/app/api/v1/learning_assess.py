"""Skill assessments: create, answer, results."""
from fastapi import APIRouter, Depends, Query

from app.dependencies.auth import current_user, get_container, rate_limit_by_user
from app.dependencies.container import Container
from app.models.user import User
from app.schemas import learning_assessment as a
from app.services.learning.assessment_service import AssessmentService

router = APIRouter(prefix="/learning", tags=["learning"])


def _svc(container: Container) -> AssessmentService:
    return container.learning.assessments


@router.post("/assessments", response_model=a.AssessmentOut, status_code=201, dependencies=[Depends(rate_limit_by_user("execution"))])
async def create_assessment(payload: a.AssessmentCreateIn, user: User = Depends(current_user),
                            container: Container = Depends(get_container)) -> a.AssessmentOut:
    return AssessmentService.view(await _svc(container).create(user.id, payload))


@router.get("/assessments", response_model=a.AssessmentListOut)
async def list_assessments(skill: str | None = Query(None, max_length=60), user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> a.AssessmentListOut:
    docs = await _svc(container).list_all(user.id, skill)
    return a.AssessmentListOut(items=[{"id": str(d["_id"]), "skill": d["skill"], "level": d["level"], "status": d["status"],
                                       "questions": len(d["questions"]), "created_at": d["created_at"],
                                       "verified_level": (d.get("outcome") or {}).get("level")} for d in docs])


@router.get("/assessments/{assessment_id}", response_model=a.AssessmentOut)
async def get_assessment(assessment_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> a.AssessmentOut:
    return AssessmentService.view(await _svc(container).get(user.id, assessment_id))


@router.post("/assessments/{assessment_id}/submit", response_model=a.ResultsOut, dependencies=[Depends(rate_limit_by_user("execution"))])
async def submit_assessment(assessment_id: str, payload: a.SubmitIn, user: User = Depends(current_user),
                            container: Container = Depends(get_container)) -> a.ResultsOut:
    return await _svc(container).submit(user.id, assessment_id, payload.answers)


@router.get("/assessments/{assessment_id}/results", response_model=a.ResultsOut)
async def assessment_results(assessment_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> a.ResultsOut:
    return await _svc(container).results(user.id, assessment_id)
