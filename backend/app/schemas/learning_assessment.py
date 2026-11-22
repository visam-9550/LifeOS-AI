"""Skill assessment drafts (untrusted LLM output) and API shapes. The answer key never leaves the server before submission."""
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field, field_validator

from app.schemas.learning import Level
from app.schemas.lenient import LList, S, level_word

QuestionType = Literal["mcq", "conceptual", "coding", "practical"]
LETTERS = "ABCD"


# ---------------------------------------------------------------- LLM drafts
class RubricDraft(BaseModel):
    criterion: S(200)
    weight: int = Field(default=1, ge=1, le=5)

    @field_validator("weight", mode="before")
    @classmethod
    def _w(cls, v: Any) -> int:
        try:
            return max(1, min(5, int(v)))
        except (TypeError, ValueError):
            return 1


class QuestionDraft(BaseModel):
    type: Annotated[str, BeforeValidator(lambda v: str(v or "mcq").strip().lower())] = "mcq"
    topic: S(60) = "general"
    text: S(600)
    options: LList(S(200)) = []
    answer_index: int | None = None
    difficulty: Annotated[str, BeforeValidator(level_word)] = "beginner"
    explanation: S(500) = ""
    rubric: LList(RubricDraft) = []
    reference_answer: S(1200) = ""


class AssessmentDraft(BaseModel):
    questions: LList(QuestionDraft) = []


class CriterionGrade(BaseModel):
    criterion: S(200)
    met: bool = False
    evidence_quote: S(300) = ""


class AnswerGrade(BaseModel):
    question_id: S(20)
    criteria: LList(CriterionGrade) = []
    feedback: S(600) = ""


class GradeDraft(BaseModel):
    grades: LList(AnswerGrade) = []


# ---------------------------------------------------------------- inputs
class AssessmentCreateIn(BaseModel):
    skill: str = Field(min_length=1, max_length=60)
    level: Level = "beginner"
    count: int = Field(default=6, ge=3, le=12)
    types: list[QuestionType] = Field(default_factory=lambda: ["mcq", "conceptual"], min_length=1, max_length=4)
    topics: str | None = Field(default=None, max_length=200, description="Optional focus topics, comma separated")

    @field_validator("skill")
    @classmethod
    def _clean(cls, v: str) -> str:
        return " ".join(v.split())


class AnswerIn(BaseModel):
    question_id: str = Field(min_length=1, max_length=20)
    response: str = Field(default="", max_length=6000)


class SubmitIn(BaseModel):
    answers: list[AnswerIn] = Field(min_length=1, max_length=20)


class AssessmentToolCreateIn(BaseModel):
    skill: str = Field(min_length=1, max_length=60)
    level: Level = "beginner"
    count: int = Field(default=6, ge=3, le=12)


class AssessmentToolSubmitIn(BaseModel):
    assessment: str = Field(default="latest", max_length=60, description="Assessment id, or 'latest'")
    answers: str = Field(min_length=1, max_length=8000, description='Numbered answers, e.g. "1: B; 2: because ..."')


class AssessmentRefIn(BaseModel):
    assessment: str = Field(default="latest", max_length=60)


# ---------------------------------------------------------------- outputs
class QuestionView(BaseModel):
    id: str
    type: str
    topic: str
    text: str
    options: list[dict[str, str]] = []  # [{key: "A", text: "..."}]
    difficulty: str
    notice: str | None = None


class AssessmentOut(BaseModel):
    id: str
    skill: str
    level: str
    status: str
    questions: list[QuestionView]
    created_at: datetime
    note: str = "AI-generated questions. A score here is evidence about this skill, not proof of mastery."


class ResultItem(BaseModel):
    question_id: str
    type: str
    topic: str
    difficulty: str
    question: str
    your_answer: str
    correct_answer: str | None = None
    score: float
    method: str
    explanation: str
    missed_criteria: list[str] = []
    executed: bool = False


class ProficiencyOut(BaseModel):
    skill: str
    verified_level: str | None
    reason: str
    confidence: str
    evidence_count: int
    assessments: int
    band_scores: dict[str, float | None]
    previous_level: str | None = None
    message: str


class GapItem(BaseModel):
    topic: str
    score: float
    evidence: int
    weak_signal: bool


class ResultsOut(BaseModel):
    assessment_id: str
    skill: str
    score_percent: float
    answered: int
    skipped: int
    results: list[ResultItem]
    proficiency: ProficiencyOut
    gaps: list[GapItem]
    note: str = "Scores come from fixed rules. Free-text answers are graded against a rubric by a model and count for less; code was not executed."
    submitted_at: datetime


class AssessmentListOut(BaseModel):
    items: list[dict[str, Any]]
