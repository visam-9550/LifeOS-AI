"""Coding mentor, projects, adaptive recommendations, career mentor and mock interviews."""
from fastapi import APIRouter, Depends, Query, Response

from app.dependencies.auth import current_user, get_container, rate_limit_by_user
from app.dependencies.container import Container
from app.models.user import User
from app.schemas import learning_career as k
from app.schemas import learning_coding as c
from app.services.learning.adaptive_service import RecommendationOut

router = APIRouter(prefix="/learning", tags=["learning"])
LLM = [Depends(rate_limit_by_user("execution"))]


# ---------------------------------------------------------------- coding mentor
@router.post("/code-review", response_model=c.CodeReviewOut, status_code=201, dependencies=LLM)
async def code_review(payload: c.CodeReviewIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> c.CodeReviewOut:
    """Reads the code and reports findings. The code is NOT run unless a sandbox is configured; `executed` says which."""
    return await container.learning.coding.review(user.id, payload)


@router.get("/code-review")
async def list_code_reviews(user: User = Depends(current_user), container: Container = Depends(get_container)) -> dict:
    return {"items": await container.learning.coding.list_reviews(user.id)}


@router.get("/code-review/{review_id}", response_model=c.CodeReviewOut)
async def get_code_review(review_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> c.CodeReviewOut:
    return await container.learning.coding.get_review(user.id, review_id)


# ---------------------------------------------------------------- projects
@router.post("/projects", response_model=c.ProjectOut, status_code=201, dependencies=LLM)
async def create_project(payload: c.ProjectCreateIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> c.ProjectOut:
    svc = container.learning.coding
    return svc.project_out(await svc.create_project(user.id, payload))


@router.get("/projects")
async def list_projects(user: User = Depends(current_user), container: Container = Depends(get_container)) -> dict:
    return {"items": await container.learning.coding.list_projects(user.id)}


@router.get("/projects/{project_id}", response_model=c.ProjectOut)
async def get_project(project_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> c.ProjectOut:
    svc = container.learning.coding
    return svc.project_out(await svc.get_project(user.id, project_id))


@router.patch("/projects/{project_id}/milestones/{milestone_id}", response_model=c.ProjectOut)
async def patch_milestone(project_id: str, milestone_id: str, payload: c.MilestonePatchIn, user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> c.ProjectOut:
    return await container.learning.coding.patch_milestone(user.id, project_id, milestone_id, payload)


@router.post("/projects/{project_id}/milestones/{milestone_id}/review", response_model=c.MilestoneReviewOut, dependencies=LLM)
async def review_milestone(project_id: str, milestone_id: str, payload: c.MilestoneReviewIn, user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> c.MilestoneReviewOut:
    return await container.learning.coding.review_milestone(user.id, project_id, milestone_id, payload)


# ---------------------------------------------------------------- adaptive
@router.get("/recommendations", response_model=RecommendationOut)
async def recommendation(roadmap: str | None = Query(None, max_length=40), goal: str | None = Query(None, max_length=200),
                         user: User = Depends(current_user), container: Container = Depends(get_container)) -> RecommendationOut:
    return await container.learning.adaptive.recommend(user.id, roadmap, goal)


# ---------------------------------------------------------------- career
@router.get("/career/roles", response_model=list[k.RoleOut])
async def career_roles(user: User = Depends(current_user), container: Container = Depends(get_container)) -> list[k.RoleOut]:
    return await container.learning.career.roles(user.id)


@router.put("/career/roles/custom", response_model=list[k.RoleOut])
async def put_custom_role(payload: k.CustomRoleIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> list[k.RoleOut]:
    return await container.learning.career.add_custom_role(user.id, payload)


@router.delete("/career/roles/custom/{name}", status_code=204)
async def delete_custom_role(name: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> Response:
    await container.learning.career.delete_custom_role(user.id, name)
    return Response(status_code=204)


@router.get("/career/alignment", response_model=k.AlignmentOut)
async def career_alignment(role: str = Query(..., min_length=1, max_length=60), user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> k.AlignmentOut:
    return await container.learning.career.alignment(user.id, role)


@router.get("/career/roadmap", response_model=k.CareerRoadmapOut)
async def career_roadmap(role: str = Query(..., min_length=1, max_length=60), user: User = Depends(current_user),
                         container: Container = Depends(get_container)) -> k.CareerRoadmapOut:
    return await container.learning.career.roadmap(user.id, role)


@router.post("/career/roadmap/goals", status_code=201)
async def career_goals(payload: k.GoalsFromRoadmapIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> dict:
    return {"created": await container.learning.career.create_goals(user.id, payload)}


@router.post("/career/resume-review", response_model=k.ResumeReviewOut, dependencies=LLM)
async def resume_review(payload: k.ResumeReviewIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> k.ResumeReviewOut:
    return await container.learning.career.resume_review(user.id, payload)


@router.post("/career/job-analysis", response_model=k.JobAnalysisOut, dependencies=LLM)
async def job_analysis(payload: k.JobAnalysisIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> k.JobAnalysisOut:
    return await container.learning.career.job_analysis(user.id, payload)


# ---------------------------------------------------------------- interviews
@router.post("/interviews", response_model=k.InterviewOut, status_code=201, dependencies=LLM)
async def create_interview(payload: k.InterviewCreateIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> k.InterviewOut:
    svc = container.learning.interviews
    return svc.view(await svc.create(user.id, payload))


@router.get("/interviews")
async def list_interviews(user: User = Depends(current_user), container: Container = Depends(get_container)) -> dict:
    return {"items": await container.learning.interviews.list_all(user.id)}


@router.get("/interviews/{interview_id}", response_model=k.InterviewOut)
async def get_interview(interview_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> k.InterviewOut:
    svc = container.learning.interviews
    return svc.view(await svc.get(user.id, interview_id))


@router.post("/interviews/{interview_id}/answer", response_model=k.AnswerEvalOut, dependencies=LLM)
async def answer_interview(interview_id: str, payload: k.InterviewAnswerIn, user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> k.AnswerEvalOut:
    return await container.learning.interviews.answer(user.id, interview_id, payload)


@router.post("/interviews/{interview_id}/finish", response_model=k.InterviewOut)
async def finish_interview(interview_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> k.InterviewOut:
    return await container.learning.interviews.finish(user.id, interview_id)
