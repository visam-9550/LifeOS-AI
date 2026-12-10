from datetime import datetime
from typing import Literal

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

from app.models.base import MongoModel, PyObjectId


class UserPreferences(BaseModel):
    theme: Literal["light", "dark", "system"] = "system"
    show_confidence: bool = False  # confidence is a model signal; hidden unless the user opts in
    expand_analysis: bool = False
    timezone: str = "UTC"  # IANA name; used to interpret dates/times in reminders, tasks and reports
    sync_reminders_to_calendar: bool = False  # mirror reminders into Google Calendar (phone alerts even when LifeOS is closed)
    planner_day_start: str = "09:00"  # working hours "Plan my day" fills (local HH:MM)
    planner_day_end: str = "18:00"

    @field_validator("timezone")
    @classmethod
    def _valid_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            raise ValueError("Unknown timezone. Use an IANA name such as 'Asia/Kolkata'.")
        return value


class User(MongoModel):
    id: PyObjectId = Field(alias="_id")
    full_name: str
    email: str  # stored normalized (trimmed + lowercased); unique index
    password_hash: str
    is_active: bool = True
    is_verified: bool = False
    preferences: UserPreferences = Field(default_factory=UserPreferences)
    created_at: datetime
    updated_at: datetime


class Session(MongoModel):
    """Server-side refresh session. The refresh token itself is only stored as a SHA-256 hash."""
    id: PyObjectId = Field(alias="_id")
    user_id: PyObjectId
    token_hash: str
    remember: bool = False
    user_agent: str | None = None
    created_at: datetime
    last_used_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
