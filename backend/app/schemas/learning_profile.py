"""Learning profile inputs/outputs (shared by the tools and the REST API)."""
import re
from datetime import date, datetime
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, field_validator, model_validator

from app.models.learning import LearningProfile
from app.schemas.learning import Level
from app.utils.sensitive import sensitive_reason

MAX_SKILLS, MAX_ROLES, MAX_COURSES, MAX_PROJECTS, MAX_HISTORY = 100, 10, 100, 50, 200


def clean(value: str) -> str:
    return " ".join(value.split())


def _safe_text(value: str) -> str:
    value = clean(value)
    reason = sensitive_reason(value)
    if reason:
        raise ValueError(f"looks like a {reason}; keep that out of your profile")
    return value


Name = Annotated[str, Field(min_length=1, max_length=60), AfterValidator(_safe_text)]
ShortText = Annotated[str, Field(min_length=1, max_length=120), AfterValidator(_safe_text)]


def skill_key(name: str) -> str:
    return clean(name).lower()


# ---------------------------------------------------------------- inputs
class SkillIn(BaseModel):
    name: Name
    level: Level | None = Field(default=None, description="The user's own estimate. Never a guess made on their behalf.")


class CourseIn(BaseModel):
    title: ShortText
    completed_on: str | None = Field(default=None, description="YYYY-MM-DD, only if the user said when")

    @field_validator("completed_on")
    @classmethod
    def _date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = date.fromisoformat(value.strip()[:10])
        if parsed > date.today():
            raise ValueError("a completed course cannot be in the future")
        return parsed.isoformat()


class ProjectIn(BaseModel):
    name: ShortText
    description: Annotated[str, Field(max_length=500), AfterValidator(_safe_text)] | None = None
    technologies: list[Name] = Field(default_factory=list, max_length=15)


class PreferencesIn(BaseModel):
    """Only fields that are sent are changed; sending null clears one."""
    learning_style: Name | None = Field(default=None, description="Only if the user stated one explicitly")
    preferred_formats: list[Name] | None = Field(default=None, max_length=8)
    hours_per_week: int | None = Field(default=None, ge=1, le=60)
    notes: Annotated[str, Field(max_length=500), AfterValidator(_safe_text)] | None = None


class ProfileCreateIn(BaseModel):
    experience_level: Level | None = None
    target_roles: list[ShortText] = Field(default_factory=list, max_length=MAX_ROLES)
    preferences: PreferencesIn | None = None
    skills: list[SkillIn] = Field(default_factory=list, max_length=MAX_SKILLS)
    courses: list[CourseIn] = Field(default_factory=list, max_length=MAX_COURSES)
    projects: list[ProjectIn] = Field(default_factory=list, max_length=MAX_PROJECTS)


class ProfilePatchIn(BaseModel):
    experience_level: Level | None = None
    clear_experience_level: bool = False
    target_roles: list[ShortText] | None = Field(default=None, max_length=MAX_ROLES, description="Replaces the whole list")
    preferences: PreferencesIn | None = None
    skills: list[SkillIn] = Field(default_factory=list, max_length=MAX_SKILLS, description="Added, or updated if already present")
    remove_skills: list[Name] = Field(default_factory=list, max_length=MAX_SKILLS)
    add_courses: list[CourseIn] = Field(default_factory=list, max_length=20)
    remove_courses: list[ShortText] = Field(default_factory=list, max_length=20, description="Course ids or words from the title")
    add_projects: list[ProjectIn] = Field(default_factory=list, max_length=10)
    remove_projects: list[ShortText] = Field(default_factory=list, max_length=10, description="Project ids or words from the name")

    @model_validator(mode="after")
    def _something_to_change(self) -> "ProfilePatchIn":
        if not self.model_fields_set:
            raise ValueError("nothing to update")
        return self


# ---------------------------------------------------------------- outputs
class SkillItem(BaseModel):
    name: str
    self_reported_level: str | None = None
    verified_level: str | None = None
    verified: bool = False
    evidence_count: int = 0
    last_assessed_at: datetime | None = None
    level_history: list[dict[str, Any]] = []


class CourseItem(BaseModel):
    id: str
    title: str
    completed_on: str | None = None


class ProjectItem(BaseModel):
    id: str
    name: str
    description: str | None = None
    technologies: list[str] = []


class HistoryItem(BaseModel):
    at: datetime
    kind: str
    detail: str


class ProfileOut(BaseModel):
    id: str
    experience_level: str | None = None
    target_roles: list[str] = []
    preferences: dict[str, Any] = {}
    skills: list[SkillItem] = []
    courses: list[CourseItem] = []
    projects: list[ProjectItem] = []
    history: list[HistoryItem] = Field(default=[], description="Most recent first (up to 30)")
    verified_skills: int = 0
    knowledge_gaps: list[dict[str, Any]] = []
    note: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, p: LearningProfile) -> "ProfileOut":
        skills = [SkillItem(name=s["name"], self_reported_level=s.get("self_reported_level"), verified_level=s.get("verified_level"),
                            verified=s.get("verified_level") is not None, evidence_count=s.get("evidence_count", 0),
                            last_assessed_at=s.get("last_assessed_at"), level_history=s.get("level_history", [])) for s in p.skills]
        return cls(id=str(p.id), experience_level=p.experience_level, target_roles=p.target_roles, preferences=p.preferences,
                   skills=skills, courses=[CourseItem(**c) for c in p.courses if "id" in c],
                   projects=[ProjectItem(**x) for x in p.projects], history=[HistoryItem(**h) for h in reversed(p.history[-30:])],
                   verified_skills=sum(1 for s in skills if s.verified), knowledge_gaps=p.knowledge_gaps,
                   note="Skill levels you enter are self-reported. A verified level appears only after assessments provide enough evidence.",
                   created_at=p.created_at, updated_at=p.updated_at)


# ---------------------------------------------------------------- chat tool input (the planner can only draft flat text fields)
_LEVEL_RE = re.compile(r"^(?P<name>.+?)\s*[:=(\-]\s*(?P<level>[A-Za-z]+)\)?\s*$")
_LEVELS = {"beginner", "intermediate", "advanced"}


def parse_skill(text: str) -> SkillIn:
    """'Python: intermediate' / 'Python (advanced)' / 'SQL' -> a skill. A level word that is not a level is an error, never ignored."""
    text = clean(text)
    m = _LEVEL_RE.match(text)
    if m:
        level = m.group("level").lower()
        if level not in _LEVELS:
            if ":" in text or "=" in text:
                raise ValueError(f"'{level}' is not a level; use beginner, intermediate or advanced")
            return SkillIn(name=text)  # e.g. "C-sharp" or "node - js": a hyphen inside a name, not a level
        return SkillIn(name=m.group("name"), level=level)
    return SkillIn(name=text)


def _split(value):
    if isinstance(value, str):
        return [p.strip() for p in value.replace("\r", "").replace("\n", ";").split(";") if p.strip()]
    return value


class ProfileToolIn(BaseModel):
    """What the assistant may record, as flat text. Separate several items with ';'. Only things the user stated."""
    experience_level: Level | None = None
    target_roles: Annotated[list[ShortText], BeforeValidator(_split)] | None = Field(default=None, max_length=MAX_ROLES, description="Replaces the list; ';' separated")
    skills: Annotated[list[str], BeforeValidator(_split)] = Field(default_factory=list, max_length=MAX_SKILLS,
                                                                  description="e.g. 'Python: intermediate; SQL'. Level only if the user gave one")
    remove_skills: Annotated[list[Name], BeforeValidator(_split)] = Field(default_factory=list, max_length=MAX_SKILLS)
    courses: Annotated[list[ShortText], BeforeValidator(_split)] = Field(default_factory=list, max_length=20, description="Completed course titles")
    projects: Annotated[list[ShortText], BeforeValidator(_split)] = Field(default_factory=list, max_length=10, description="Project names")
    learning_style: Name | None = Field(default=None, description="Only if the user said how they like to learn")
    hours_per_week: int | None = Field(default=None, ge=1, le=60)

    @field_validator("skills")
    @classmethod
    def _skills(cls, value: list[str]) -> list[str]:
        for item in value:
            parse_skill(item)  # fail early with a clear message
        return value

    def to_patch(self) -> ProfilePatchIn:
        prefs = {k: getattr(self, k) for k in ("learning_style", "hours_per_week") if getattr(self, k) is not None}
        return ProfilePatchIn.model_validate({
            **({"experience_level": self.experience_level} if self.experience_level else {}),
            **({"target_roles": self.target_roles} if self.target_roles is not None else {}),
            **({"preferences": prefs} if prefs else {}),
            "skills": [parse_skill(x).model_dump() for x in self.skills], "remove_skills": self.remove_skills,
            "add_courses": [{"title": t} for t in self.courses], "add_projects": [{"name": n} for n in self.projects]})
