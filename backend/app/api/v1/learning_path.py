"""Structured roadmaps, lessons and the progress overview."""
from fastapi import APIRouter, Depends, Query

from app.dependencies.auth import current_user, get_container, rate_limit_by_user
from app.dependencies.container import Container
from app.models.user import User
from app.schemas import learning_roadmap as r

router = APIRouter(prefix="/learning", tags=["learning"])
LLM = [Depends(rate_limit_by_user("execution"))]


@router.post("/roadmaps/v2", response_model=r.RoadmapV2Out, status_code=201, dependencies=LLM)
async def create_roadmap(payload: r.RoadmapCreateIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> r.RoadmapV2Out:
    """Creates a NEW version for the goal (older versions are kept). The older flat POST /roadmaps is unchanged."""
    svc = container.learning.roadmaps
    doc = await svc.generate(user.id, payload.goal, payload.level)
    return svc.view(doc, await svc.completed_keys(user.id, doc["goal_id"]))


@router.get("/roadmaps", response_model=r.RoadmapListOut)
async def list_roadmaps(goal: str | None = Query(None, max_length=200), user: User = Depends(current_user),
                        container: Container = Depends(get_container)) -> r.RoadmapListOut:
    return r.RoadmapListOut(items=await container.learning.roadmaps.list_all(user.id, goal))


@router.get("/roadmaps/{roadmap_id}", response_model=r.RoadmapV2Out)
async def get_roadmap(roadmap_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> r.RoadmapV2Out:
    return await container.learning.roadmaps.view_by_id(user.id, roadmap_id)


@router.patch("/roadmaps/{roadmap_id}", response_model=r.RoadmapV2Out)
async def patch_roadmap(roadmap_id: str, payload: r.RoadmapPatchIn, user: User = Depends(current_user),
                        container: Container = Depends(get_container)) -> r.RoadmapV2Out:
    return await container.learning.roadmaps.patch(user.id, roadmap_id, payload)


@router.get("/lessons/{lesson_id}", response_model=r.LessonContentOut, dependencies=LLM)
async def lesson_content(lesson_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> r.LessonContentOut:
    """`lesson_id` is the composite id from the roadmap: '<roadmap id>:<lesson id>'. Generated on first view, then stored."""
    return await container.learning.lessons.content(user.id, lesson_id)


@router.post("/lessons/{lesson_id}/complete", response_model=r.LessonCompleteOut)
async def complete_lesson(lesson_id: str, payload: r.CheckAnswerIn, user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> r.LessonCompleteOut:
    return await container.learning.lessons.complete(user.id, lesson_id, payload.answers)


@router.get("/overview", response_model=r.OverviewOut)
async def overview(user: User = Depends(current_user), container: Container = Depends(get_container)) -> r.OverviewOut:
    return await container.learning.overview.overview(user.id)
