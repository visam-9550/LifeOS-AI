"""Direct access to learning goals, roadmaps and progress. Same rules as the learning agent."""
from fastapi import APIRouter, Depends, Query

from app.dependencies.auth import current_user, get_container, rate_limit_by_user
from app.dependencies.container import Container
from app.models.user import User
from app.schemas import learning as s
from app.tools.learning import roadmap_out

router = APIRouter(prefix="/learning", tags=["learning"])


@router.post("/goals", response_model=s.GoalItem, status_code=201)
async def create_goal(payload: s.GoalCreateIn, user: User = Depends(current_user),
                      container: Container = Depends(get_container)) -> s.GoalItem:
    return s.GoalItem.from_model(await container.learning_service.create_goal(user.id, payload))


@router.get("/goals", response_model=s.GoalListOut)
async def list_goals(user: User = Depends(current_user), container: Container = Depends(get_container)) -> s.GoalListOut:
    return s.GoalListOut(items=[s.GoalItem.from_model(g) for g in await container.learning_service.list_goals(user.id)])


@router.post("/roadmaps", response_model=s.RoadmapOut, status_code=201, dependencies=[Depends(rate_limit_by_user("execution"))])
async def generate_roadmap(payload: s.RoadmapIn, user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> s.RoadmapOut:
    """Generates (AI) and stores a roadmap. `goal` is a goal id or words from its topic."""
    return roadmap_out(await container.learning_service.generate_roadmap(user.id, payload.goal, payload.replace))


@router.get("/progress", response_model=s.ProgressOut)
async def progress(goal: str | None = Query(None, max_length=200), user: User = Depends(current_user),
                   container: Container = Depends(get_container)) -> s.ProgressOut:
    return s.ProgressOut(items=await container.learning_service.progress(user.id, goal))
