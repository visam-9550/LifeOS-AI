"""Structured, versioned roadmaps and lessons: LLM drafts (untrusted) and API shapes."""
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, Field

from app.schemas.learning import Level
from app.schemas.lenient import LList, S, level_word
from app.schemas.planner import Ref


def _minutes(value: Any) -> int:
    try:
        return max(10, min(240, int(value)))
    except (TypeError, ValueError):
        return 45


# ---------------------------------------------------------------- roadmap drafts
class LessonDraft(BaseModel):
    title: S(120)
    estimated_minutes: Annotated[int, BeforeValidator(_minutes)] = 45
    concepts: LList(S(80)) = []


class ModuleDraft(BaseModel):
    title: S(120)
    objectives: LList(S(200)) = []
    lessons: LList(LessonDraft) = []
    exercises: LList(S(300)) = []
    project: S(300) = ""
    prerequisites: LList(S(120)) = []
    completion_criteria: LList(S(200)) = []


class PhaseDraft(BaseModel):
    title: S(120)
    modules: LList(ModuleDraft) = []


class SkillTargetDraft(BaseModel):
    name: S(60)
    target_level: Annotated[str, BeforeValidator(level_word)] = "intermediate"


class RoadmapPlanDraft(BaseModel):
    summary: S(400) = ""
    required_skills: LList(SkillTargetDraft) = []
    phases: LList(PhaseDraft) = []


# ---------------------------------------------------------------- lesson drafts
class CodeExampleDraft(BaseModel):
    title: S(120) = ""
    language: S(30) = ""
    code: S(6000) = ""
    explanation: S(1200) = ""


class CheckDraft(BaseModel):
    question: S(400)
    options: LList(S(200)) = []
    answer_index: int | None = None
    explanation: S(400) = ""


class LessonContentDraft(BaseModel):
    objective: S(400) = ""
    explanation: S(4000) = ""
    why_it_matters: S(1200) = ""
    use_case: S(1500) = ""
    workflow: S(2000) = ""
    steps: LList(S(500)) = []
    code_examples: LList(CodeExampleDraft) = []
    expected_output: S(1500) = ""
    common_errors: LList(S(500)) = []
    debugging_exercise: S(2000) = ""
    assignment: S(2000) = ""
    knowledge_check: LList(CheckDraft) = []
    completion_criteria: LList(S(300)) = []


# ---------------------------------------------------------------- inputs
class RoadmapCreateIn(BaseModel):
    goal: Ref
    level: Level | None = Field(default=None, description="Overrides the goal level for this roadmap")


class RoadmapPatchIn(BaseModel):
    notes: str | None = Field(default=None, max_length=1000)
    archived: bool | None = None
    skip_lessons: list[str] = Field(default_factory=list, max_length=100)
    unskip_lessons: list[str] = Field(default_factory=list, max_length=100)


class CheckAnswerIn(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict, description="Knowledge-check answers keyed by question number: {\"1\": \"B\"}")


class RoadmapToolIn(BaseModel):
    goal: Ref
    level: Level | None = None


# ---------------------------------------------------------------- outputs
class LessonRef(BaseModel):
    id: str  # "<roadmap id>:<lesson id>": addressable on its own
    title: str
    estimated_minutes: int
    concepts: list[str] = []
    completed: bool = False
    skipped: bool = False


class ModuleOut(BaseModel):
    id: str
    title: str
    objectives: list[str] = []
    prerequisites: list[str] = []
    lessons: list[LessonRef]
    exercises: list[str] = []
    project: str = ""
    completion_criteria: list[str] = []
    completed: bool = False


class PhaseOut(BaseModel):
    id: str
    title: str
    modules: list[ModuleOut]


class GapRow(BaseModel):
    skill: str
    target_level: str
    current_level: str | None
    source: str  # verified | self_reported | none
    status: str  # met | met_self_reported | gap
    steps_to_target: int


class ScheduleOut(BaseModel):
    total_hours: float
    weekly_hours: int | None
    weeks_needed: int | None
    weeks_available: float | None
    fits_target: bool | None
    note: str


class RoadmapProgress(BaseModel):
    lessons_total: int
    lessons_done: int
    lessons_skipped: int
    modules_done: int
    modules_total: int
    percent: float


class RoadmapV2Out(BaseModel):
    id: str
    goal_id: str
    topic: str
    version: int
    status: str
    level: str
    summary: str
    required_skills: list[dict[str, str]]
    gap_analysis: list[GapRow]
    phases: list[PhaseOut]
    schedule: ScheduleOut
    progress: RoadmapProgress
    notes: str = ""
    supersedes: str | None = None
    origin: str = "generated"
    created_at: datetime
    note: str = "AI-generated plan. Nothing here counts as progress until you complete it or an assessment verifies it."


class RoadmapListOut(BaseModel):
    items: list[dict[str, Any]]


class LessonContentOut(BaseModel):
    id: str
    title: str
    module: str
    roadmap_id: str
    objective: str
    explanation: str
    why_it_matters: str
    use_case: str
    workflow: str
    steps: list[str]
    code_examples: list[dict[str, str]]
    expected_output: str
    common_errors: list[str]
    debugging_exercise: str
    assignment: str
    knowledge_check: list[dict[str, Any]]  # question + options only; the key is revealed by the completion result
    completion_criteria: list[str]
    completed: bool
    origin: str = "generated"
    note: str = "AI-generated lesson. Code samples were not run by the platform: run and test them yourself."


class CheckResult(BaseModel):
    number: int
    your_answer: str
    correct_answer: str
    correct: bool
    explanation: str = ""


class LessonCompleteOut(BaseModel):
    lesson_id: str
    title: str
    already_completed: bool
    check_percent: float | None = None
    verified_by_check: bool = False
    check_results: list[CheckResult] = []
    roadmap_percent: float
    message: str


class OverviewOut(BaseModel):
    streak_days: int
    active_days_last_30: int
    goals: list[dict[str, Any]]
    roadmaps: list[dict[str, Any]]
    assessments_taken: int
    verified_skills: int
    self_reported_skills: int
    knowledge_gaps: list[dict[str, Any]]
    hours_logged: float
    recent: list[dict[str, Any]]
    note: str = "Every figure is computed from what you recorded or completed. Nothing is estimated."
