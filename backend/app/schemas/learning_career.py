"""Career and interview drafts (untrusted LLM output) and API shapes."""
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field, field_validator

from app.schemas.learning import Level
from app.schemas.lenient import LList, S

DIMENSIONS = ("technical_correctness", "clarity", "completeness", "problem_solving", "communication", "practical_understanding")


def _snake(v: Any) -> str:
    return str(v or "").strip().lower().replace(" ", "_").replace("-", "_")


def _score(v: Any) -> int | None:
    try:
        return max(0, min(5, round(float(v))))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- drafts
class PointDraft(BaseModel):
    point: S(500) = ""
    quote: S(300) = ""
    suggestion: S(500) = ""


class ResumeDraft(BaseModel):
    summary: S(600) = ""
    strengths: LList(PointDraft) = []
    weaknesses: LList(PointDraft) = []
    suggestions: LList(S(500)) = []
    missing_for_role: LList(S(200)) = []


class JobDraft(BaseModel):
    title: S(120) = ""
    seniority: S(60) = ""
    required_skills: LList(S(60)) = []
    preferred_skills: LList(S(60)) = []
    responsibilities: LList(S(300)) = []


class InterviewQuestionDraft(BaseModel):
    text: S(600) = ""
    topic: S(80) = "general"
    strong_answer_covers: LList(S(300)) = []


class InterviewDraft(BaseModel):
    questions: LList(InterviewQuestionDraft) = []


class DimensionScoreDraft(BaseModel):
    dimension: Annotated[str, BeforeValidator(_snake)] = ""
    score: Annotated[int | None, BeforeValidator(_score)] = None
    reason: S(300) = ""
    evidence_quote: S(300) = ""


class EvalPointDraft(BaseModel):
    point: S(400) = ""
    quote: S(300) = ""


class AnswerEvalDraft(BaseModel):
    scores: LList(DimensionScoreDraft) = []
    strengths: LList(EvalPointDraft) = []
    improvements: LList(EvalPointDraft) = []
    follow_up: S(500) = ""


# ---------------------------------------------------------------- inputs
class RequirementIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    level: Level = "intermediate"
    weight: int = Field(default=3, ge=1, le=5)
    aliases: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("name")
    @classmethod
    def _n(cls, v: str) -> str:
        return " ".join(v.split())


class CustomRoleIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    requirements: list[RequirementIn] = Field(min_length=1, max_length=20)

    @field_validator("name")
    @classmethod
    def _n(cls, v: str) -> str:
        return " ".join(v.split())


class ResumeReviewIn(BaseModel):
    text: str = Field(min_length=50, max_length=12000)
    role: str = Field(min_length=1, max_length=60)


class JobAnalysisIn(BaseModel):
    text: str = Field(min_length=50, max_length=12000)
    role: str | None = Field(default=None, max_length=60)


class GoalsFromRoadmapIn(BaseModel):
    role: str = Field(min_length=1, max_length=60)
    skills: list[str] = Field(min_length=1, max_length=10, description="Requirement names from the career roadmap")


class InterviewCreateIn(BaseModel):
    role: str = Field(min_length=1, max_length=60)
    level: Level = "intermediate"
    kind: Literal["technical", "behavioral", "coding"] = "technical"
    count: int = Field(default=5, ge=3, le=10)


class InterviewAnswerIn(BaseModel):
    question_id: str = Field(min_length=1, max_length=20)
    answer: str = Field(min_length=1, max_length=6000)


class AlignmentToolIn(BaseModel):
    role: str = Field(min_length=1, max_length=60)


class InterviewToolIn(BaseModel):
    role: str = Field(min_length=1, max_length=60)
    level: Level = "intermediate"
    kind: Literal["technical", "behavioral", "coding"] = "technical"
    count: int = Field(default=5, ge=3, le=10)


# ---------------------------------------------------------------- outputs
class RoleOut(BaseModel):
    name: str
    custom: bool
    requirements: list[dict[str, Any]]


class AlignmentOut(BaseModel):
    role: str
    alignment_percent: float
    verified_percent: float
    met: int
    total: int
    requirements: list[dict[str, Any]]
    changed_since_last: float | None = None
    disclaimer: str
    computed_at: datetime


class CareerStepOut(BaseModel):
    requirement: str
    action: str
    from_level: str | None
    to_level: str
    why: str
    priority: int


class CareerRoadmapOut(BaseModel):
    role: str
    alignment_percent: float
    steps: list[CareerStepOut]
    history: list[dict[str, Any]]
    disclaimer: str


class PointOut(BaseModel):
    point: str
    quote: str
    suggestion: str = ""


class ResumeReviewOut(BaseModel):
    role: str
    summary: str
    strengths: list[PointOut]
    weaknesses: list[PointOut]
    suggestions: list[str]
    missing_for_role: list[str]
    alignment_percent: float
    dropped_unsupported: int
    note: str = ("Feedback quotes your resume; anything the model could not tie to your text was dropped. Contact details were removed before analysis. "
                 "This is advice, not a prediction of hiring outcomes.")


class JobAnalysisOut(BaseModel):
    title: str
    seniority: str
    required: list[dict[str, Any]]
    preferred: list[dict[str, Any]]
    responsibilities: list[str]
    coverage_percent: float
    role_alignment_percent: float | None = None
    note: str = "Skills were extracted from the text you pasted and matched against YOUR recorded skills. It says nothing about whether you would be hired."


class DimensionOut(BaseModel):
    dimension: str
    score: int
    reason: str
    evidence_quote: str = ""
    quote_verified: bool = False


class AnswerEvalOut(BaseModel):
    question_id: str
    dimensions: list[DimensionOut]
    overall_percent: float
    strengths: list[dict[str, Any]]
    improvements: list[dict[str, Any]]
    follow_up: dict[str, Any] | None = None
    note: str = "Scored 0-5 per dimension from what you wrote. Quotes are checked against your answer; this is practice feedback, not an employer's assessment."


class InterviewOut(BaseModel):
    id: str
    role: str
    level: str
    kind: str
    status: str
    questions: list[dict[str, Any]]
    answers: list[dict[str, Any]]
    summary: dict[str, Any] | None = None
    created_at: datetime
