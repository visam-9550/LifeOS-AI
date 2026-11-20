from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.base import MongoModel, PyObjectId


class UserPreferences(BaseModel):
    theme: Literal["light", "dark", "system"] = "system"
    show_confidence: bool = False  # confidence is a model signal; hidden unless the user opts in
    expand_analysis: bool = False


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
