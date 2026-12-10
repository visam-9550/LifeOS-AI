from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.user import User, UserPreferences


class UserResponse(BaseModel):
    """Public user view. Never includes the password hash."""
    id: str
    full_name: str
    email: EmailStr
    is_active: bool
    is_verified: bool
    preferences: UserPreferences

    @classmethod
    def from_model(cls, user: User) -> "UserResponse":
        return cls(id=str(user.id), full_name=user.full_name, email=user.email, is_active=user.is_active,
                   is_verified=user.is_verified, preferences=user.preferences)


class PreferencesUpdate(BaseModel):
    theme: Literal["light", "dark", "system"] | None = None
    show_confidence: bool | None = None
    expand_analysis: bool | None = None
    timezone: str | None = Field(default=None, max_length=64)
    sync_reminders_to_calendar: bool | None = None
    planner_day_start: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    planner_day_end: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")

    @field_validator("timezone")
    @classmethod
    def _valid_timezone(cls, value: str | None) -> str | None:
        return UserPreferences(timezone=value).timezone if value is not None else None


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    preferences: PreferencesUpdate | None = None
