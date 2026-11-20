from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, field_validator

from app.models.learning import LearningGoal
from app.schemas.planner import Ref, WhenStr, _lower

Level = Annotated[Literal["beginner", "intermediate", "advanced"], BeforeValidator(_lower)]


# ---------------------------------------------------------------- LLM drafts (untrusted until validated)
class MilestoneDraft(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=300)
    estimated_hours: int = Field(ge=1, le=100)


class RoadmapDraft(BaseModel):
    milestones: list[MilestoneDraft] = Field(min_length=3, max_length=12)


class QuestionDraft(BaseModel):
    text: str = Field(min_length=3, max_length=300)
    options: list[Annotated[str, Field(min_length=1, max_length=150)]] = Field(min_length=4, max_length=4)
    answer_index: int = Field(ge=0, le=3)


class QuizDraft(BaseModel):
    questions: list[QuestionDraft] = Field(min_length=3, max_length=10)


# ---------------------------------------------------------------- inputs
class GoalCreateIn(BaseModel):
    topic: str = Field(min_length=1, max_length=120)
    level: Level | None = None
    target_date: WhenStr | None = None
    hours_per_week: int | None = Field(default=None, ge=1, le=60)

    @field_validator("topic")
    @classmethod
    def _clean(cls, value: str) -> str:
        return " ".join(value.split())


class RoadmapIn(BaseModel):
    goal: Ref
    replace: bool = False


class StudyPlanIn(BaseModel):
    goal: Ref
    hours_per_week: int | None = Field(default=None, ge=1, le=60)


class ProgressLogIn(BaseModel):
    goal: Ref
    hours: float = Field(gt=0, le=24, description="Hours studied in this session")


class CompleteLessonIn(BaseModel):
    goal: Ref
    lesson: str = Field(min_length=1, max_length=200, description="Roadmap milestone words or id (m1, m2...), or a free-text lesson")


class QuizCreateIn(BaseModel):
    goal: Ref
    count: int = Field(default=5, ge=3, le=10)
    focus: str | None = Field(default=None, max_length=120)


class QuizEvaluateIn(BaseModel):
    quiz: Ref = Field(description="Quiz id, or the goal whose latest quiz is being answered")
    answers: str = Field(min_length=1, max_length=200, description='Letters in question order ("B,C,A") or "1:B 2:C"')


class ProgressQueryIn(BaseModel):
    goal: Ref | None = None


# ---------------------------------------------------------------- outputs
class GoalItem(BaseModel):
    id: str
    topic: str
    level: str | None = None
    target_date: str | None = None
    hours_per_week: int | None = None
    status: str
    has_roadmap: bool
    has_study_plan: bool

    @classmethod
    def from_model(cls, g: LearningGoal) -> "GoalItem":
        return cls(id=str(g.id), topic=g.topic, level=g.level, target_date=g.target_date, hours_per_week=g.hours_per_week,
                   status=g.status, has_roadmap=g.roadmap is not None, has_study_plan=g.study_plan is not None)


class GoalListOut(BaseModel):
    items: list[GoalItem]


class MilestoneItem(BaseModel):
    id: str
    title: str
    description: str
    estimated_hours: int


class RoadmapOut(BaseModel):
    goal_id: str
    topic: str
    origin: Literal["generated"] = "generated"  # AI-generated suggestion: not something the user has done
    generated_at: datetime
    milestones: list[MilestoneItem]
    total_hours: int


class WeekItem(BaseModel):
    milestone: str
    hours: int


class WeekPlan(BaseModel):
    week: int
    items: list[WeekItem]
    hours: int


class StudyPlanOut(BaseModel):
    goal_id: str
    topic: str
    origin: Literal["derived"] = "derived"  # arithmetic over the roadmap: no new content
    hours_per_week: int
    total_weeks: int
    weeks: list[WeekPlan]


class HoursOut(BaseModel):
    goal_id: str
    topic: str
    hours_added: float
    total_hours: float


class LessonOut(BaseModel):
    goal_id: str
    topic: str
    lesson: str
    milestone_id: str | None = None
    custom: bool = False  # recorded as a free-text lesson, not matched to a roadmap milestone
    already_completed: bool = False
    percent_complete: int | None = None


class QuizOption(BaseModel):
    key: str
    text: str


class QuizQuestion(BaseModel):
    number: int
    text: str
    options: list[QuizOption]


class QuizOut(BaseModel):
    quiz_id: str
    goal_id: str
    topic: str
    origin: Literal["generated"] = "generated"
    questions: list[QuizQuestion]


class QuestionResult(BaseModel):
    number: int
    correct: bool
    your_answer: str
    correct_answer: str


class QuizResultOut(BaseModel):
    quiz_id: str
    topic: str
    score: int
    total: int
    percent: int
    results: list[QuestionResult]


class GoalProgress(BaseModel):
    goal: GoalItem
    milestones_total: int
    milestones_completed: int
    percent_complete: int
    lessons_completed: int
    hours_logged: float
    quiz_attempts: int
    best_quiz_percent: int | None = None
    next_step: str


class ProgressOut(BaseModel):
    items: list[GoalProgress]
