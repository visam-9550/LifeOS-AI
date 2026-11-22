"""Code review and project drafts (untrusted LLM output) and API shapes."""
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, Field

from app.schemas.learning import Level
from app.schemas.lenient import LList, S, level_word
from app.schemas.planner import Ref

CATEGORIES = ("correctness", "edge_cases", "readability", "maintainability", "security", "performance")
SEVERITIES = ("info", "warning", "error")


def _int_or_none(v: Any) -> int | None:
    try:
        return int(v) if v is not None and v != "" else None
    except (TypeError, ValueError):
        return None


def _lower(v: Any) -> str:
    return str(v or "").strip().lower().replace(" ", "_").replace("-", "_")


# ---------------------------------------------------------------- code review drafts
class DimensionDraft(BaseModel):
    category: Annotated[str, BeforeValidator(_lower)] = ""
    score: Annotated[int | None, BeforeValidator(_int_or_none)] = None
    reason: S(300) = ""


class FindingDraft(BaseModel):
    category: Annotated[str, BeforeValidator(_lower)] = ""
    severity: Annotated[str, BeforeValidator(_lower)] = "info"
    line: Annotated[int | None, BeforeValidator(_int_or_none)] = None
    message: S(500) = ""
    suggestion: S(600) = ""


class ComplexityDraft(BaseModel):
    time: S(80) = ""
    space: S(80) = ""
    notes: S(400) = ""


class SuggestedTestDraft(BaseModel):
    name: S(80) = ""
    input: S(400) = ""
    expected: S(400) = ""


class CodeReviewDraft(BaseModel):
    summary: S(800) = ""
    scores: LList(DimensionDraft) = []
    findings: LList(FindingDraft) = []
    complexity: ComplexityDraft = ComplexityDraft()
    suggested_tests: LList(SuggestedTestDraft) = []
    hints: LList(S(400)) = []
    refactoring: LList(S(500)) = []


# ---------------------------------------------------------------- project drafts
class MilestoneDraft(BaseModel):
    title: S(120) = ""
    tasks: LList(S(300)) = []
    deliverable: S(300) = ""


class SnippetDraft(BaseModel):
    title: S(120) = ""
    language: S(30) = ""
    code: S(4000) = ""
    explanation: S(600) = ""


class ProjectDraft(BaseModel):
    title: S(120) = ""
    problem_statement: S(1500) = ""
    learning_outcomes: LList(S(300)) = []
    prerequisites: LList(S(200)) = []
    tech_stack: LList(S(80)) = []
    requirements: LList(S(400)) = []
    architecture: S(2500) = ""
    milestones: LList(MilestoneDraft) = []
    code_examples: LList(SnippetDraft) = []
    testing: S(1000) = ""
    deployment: S(1000) = ""
    evaluation_criteria: LList(S(300)) = []


class ReviewItemDraft(BaseModel):
    text: S(500) = ""
    quote: S(300) = ""


class ProjectReviewDraft(BaseModel):
    done_well: LList(ReviewItemDraft) = []
    missing: LList(ReviewItemDraft) = []
    bugs: LList(ReviewItemDraft) = []
    next_steps: LList(S(400)) = []


# ---------------------------------------------------------------- inputs
class CodeReviewIn(BaseModel):
    code: str = Field(min_length=1, max_length=20000)
    language: str = Field(default="", max_length=30)
    task: str | None = Field(default=None, max_length=1000, description="What the code is supposed to do")
    focus: str | None = Field(default=None, max_length=200)


class CodeToolIn(BaseModel):
    code: str = Field(min_length=1, max_length=20000)
    language: str = Field(default="", max_length=30)
    task: str | None = Field(default=None, max_length=1000)


class ProjectCreateIn(BaseModel):
    topic: str = Field(min_length=1, max_length=120)
    level: Level = "beginner"
    goal: Ref | None = Field(default=None, description="Optional learning goal this project belongs to")


class ProjectToolIn(BaseModel):
    topic: str = Field(min_length=1, max_length=120)
    level: Level = "beginner"


class MilestonePatchIn(BaseModel):
    status: Annotated[str, BeforeValidator(_lower)] | None = None
    notes: str | None = Field(default=None, max_length=1000)


class MilestoneReviewIn(BaseModel):
    submission: str = Field(min_length=1, max_length=8000, description="What you built or wrote for this milestone")
    code: str | None = Field(default=None, max_length=20000)


# ---------------------------------------------------------------- outputs
class DimensionOut(BaseModel):
    category: str
    score: int
    reason: str


class FindingOut(BaseModel):
    category: str
    severity: str
    line: int | None = None
    message: str
    suggestion: str = ""


class CodeReviewOut(BaseModel):
    id: str
    language: str
    summary: str
    scores: list[DimensionOut]
    overall: float | None
    findings: list[FindingOut]
    complexity: dict[str, str]
    suggested_tests: list[dict[str, str]]
    hints: list[str]
    refactoring: list[str]
    executed: bool
    execution: dict[str, Any] | None = None
    note: str
    created_at: datetime


class ProjectMilestoneOut(BaseModel):
    id: str
    title: str
    tasks: list[str]
    deliverable: str
    status: str
    notes: str = ""
    reviews: int = 0


class ProjectOut(BaseModel):
    id: str
    title: str
    level: str
    topic: str
    problem_statement: str
    learning_outcomes: list[str]
    prerequisites: list[str]
    tech_stack: list[str]
    requirements: list[str]
    architecture: str
    milestones: list[ProjectMilestoneOut]
    code_examples: list[dict[str, str]]
    testing: str
    deployment: str
    evaluation_criteria: list[str]
    progress_percent: float
    milestones_done: int
    created_at: datetime
    origin: str = "generated"
    note: str = "AI-generated project plan. Code samples were not run; progress counts only milestones you mark done."


class ReviewLineOut(BaseModel):
    text: str
    quote: str = ""
    quote_verified: bool = False


class MilestoneReviewOut(BaseModel):
    milestone_id: str
    done_well: list[ReviewLineOut]
    missing: list[ReviewLineOut]
    bugs: list[ReviewLineOut]
    next_steps: list[str]
    executed: bool = False
    note: str = "Reviewed by reading what you submitted. Nothing was run. The milestone status changes only when you change it."
