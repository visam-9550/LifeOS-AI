"""Direct access to learning goals, roadmaps and progress. Same rules as the learning agent."""
from fastapi import APIRouter, Depends, Query

from app.dependencies.auth import current_user, get_container, rate_limit_by_user
from app.dependencies.container import Container
from app.models.user import User
from app.schemas import learning as s
from app.schemas import learning_profile as lp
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


@router.patch("/goals/{goal_id}", response_model=s.GoalItem)
async def update_goal(goal_id: str, payload: s.GoalChanges, user: User = Depends(current_user),
                      container: Container = Depends(get_container)) -> s.GoalItem:
    """The id in the path wins over any `goal` field in the body."""
    data = s.GoalPatchIn.model_validate({**payload.model_dump(exclude_unset=True), "goal": goal_id})
    return s.GoalItem.from_model(await container.learning_service.update_goal(user.id, data))


@router.post("/profile", response_model=lp.ProfileOut, status_code=201)
async def create_profile(payload: lp.ProfileCreateIn, user: User = Depends(current_user),
                         container: Container = Depends(get_container)) -> lp.ProfileOut:
    return lp.ProfileOut.from_model(await container.learning_profile_service.create(user.id, payload))


@router.get("/profile", response_model=lp.ProfileOut)
async def get_profile(user: User = Depends(current_user), container: Container = Depends(get_container)) -> lp.ProfileOut:
    return lp.ProfileOut.from_model(await container.learning_profile_service.get(user.id))


@router.patch("/profile", response_model=lp.ProfileOut)
async def update_profile(payload: lp.ProfilePatchIn, user: User = Depends(current_user),
                         container: Container = Depends(get_container)) -> lp.ProfileOut:
    return lp.ProfileOut.from_model(await container.learning_profile_service.update(user.id, payload))
