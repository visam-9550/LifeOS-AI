"""Learning documents.

Two kinds of content are kept strictly apart:
  * generated  - roadmaps and quizzes produced by the LLM (stored with origin="generated"; never counted as progress)
  * user       - lessons the user says they completed, hours logged and quiz attempts (origin="user")
"""
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.models.base import MongoModel, PyObjectId


class LearningGoal(MongoModel):
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    topic: str
    level: Literal["beginner", "intermediate", "advanced"] | None = None
    target_date: str | None = None
    hours_per_week: int | None = None
    status: Literal["active", "completed", "archived"] = "active"
    # Module 4 (additive; older goals simply lack them)
    target_role: str | None = None
    skills: list[str] = Field(default_factory=list)
    priority: Literal["low", "medium", "high"] | None = None
    roadmap: dict[str, Any] | None = None  # {"origin": "generated", "generated_at", "milestones": [{id,title,description,estimated_hours}]}
    study_plan: dict[str, Any] | None = None  # {"origin": "derived", "hours_per_week", "weeks": [...]}  (computed from the roadmap)
    created_at: datetime
    updated_at: datetime


class LearningEvent(MongoModel):
    """One row in learning_progress."""
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    goal_id: PyObjectId
    kind: Literal["lesson_completed", "hours_logged", "quiz_created", "quiz_attempt"]
    origin: Literal["user", "generated"]
    data: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class LearningProfile(MongoModel):
    """One per user. Everything here is stated by the user, except `verified_level`, which only assessments may set."""
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    version: int = 1  # optimistic concurrency: every write checks and bumps it
    experience_level: Literal["beginner", "intermediate", "advanced"] | None = None
    target_roles: list[str] = Field(default_factory=list)
    preferences: dict[str, Any] = Field(default_factory=dict)
    # {key, name, self_reported_level, verified_level, evidence_count, last_assessed_at, added_at, updated_at}
    skills: list[dict[str, Any]] = Field(default_factory=list)
    courses: list[dict[str, Any]] = Field(default_factory=list)  # {id, title, completed_on, added_at}
    projects: list[dict[str, Any]] = Field(default_factory=list)  # {id, name, description, technologies, added_at}
    history: list[dict[str, Any]] = Field(default_factory=list)  # {at, kind, detail}; newest last, capped
    knowledge_gaps: list[dict[str, Any]] = Field(default_factory=list)  # {skill, topic, score, evidence, updated_at}; computed from assessments
    created_at: datetime
    updated_at: datetime
