import re

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.schemas.user import UserResponse

COMMON_PASSWORDS = {"password", "password1", "password123", "qwerty123", "letmein123", "welcome123",
                    "iloveyou123", "admin12345", "1234567890", "abcdefghij"}


def validate_password_strength(password: str) -> str:
    """Mirrored by the frontend zod schema (frontend/schemas/auth.ts)."""
    if len(password) < 10:
        raise ValueError("Password must be at least 10 characters long")
    if not re.search(r"[a-z]", password) or not re.search(r"[A-Z]", password):
        raise ValueError("Password must include both uppercase and lowercase letters")
    if not re.search(r"\d", password):
        raise ValueError("Password must include at least one number")
    if not re.search(r"[^A-Za-z0-9]", password):
        raise ValueError("Password must include at least one symbol")
    if password.lower() in COMMON_PASSWORDS:
        raise ValueError("Password is too common")
    return password


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(max_length=128)
    confirm_password: str = Field(max_length=128)
    timezone: str | None = Field(default=None, max_length=64, description="The browser's IANA timezone; ignored when unknown")

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str | None) -> str | None:
        from zoneinfo import ZoneInfo
        if not value:
            return None
        try:
            ZoneInfo(value)
        except Exception:  # noqa: BLE001  an unknown zone falls back to UTC instead of failing sign-up
            return None
        return value

    @field_validator("full_name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("Full name must be at least 2 characters")
        return value

    @field_validator("password")
    @classmethod
    def _password(cls, value: str) -> str:
        return validate_password_strength(value)

    @model_validator(mode="after")
    def _match(self) -> "RegisterRequest":
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match")
        if self.email.split("@")[0].lower() in self.password.lower() and len(self.email.split("@")[0]) >= 4:
            raise ValueError("Password must not contain your email name")
        return self


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    remember_me: bool = False


class AuthResponse(BaseModel):
    user: UserResponse
