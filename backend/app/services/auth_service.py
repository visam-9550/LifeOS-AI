"""Registration, login, refresh-token rotation and logout."""
from dataclasses import dataclass
from datetime import timedelta

from app.core.config import Settings
from app.core.errors import (AccountDisabledError, AuthenticationError, InvalidCredentialsError)
from app.core.logging import audit
from app.core.security import (create_access_token, generate_token, hash_password, hash_token,
                               password_needs_rehash, verify_dummy_password, verify_password)
from app.models.user import User
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import RegisterRequest
from app.utils.time import utcnow


@dataclass(frozen=True)
class IssuedSession:
    user: User
    access_token: str
    refresh_token: str
    csrf_token: str
    remember: bool


class AuthService:
    def __init__(self, settings: Settings, users: UserRepository, sessions: SessionRepository) -> None:
        self._settings = settings
        self._users = users
        self._sessions = sessions

    def _refresh_expiry(self, remember: bool):
        delta = timedelta(days=self._settings.refresh_ttl_days_remember) if remember \
            else timedelta(hours=self._settings.refresh_ttl_hours_session)
        return utcnow() + delta

    async def _issue(self, user: User, remember: bool, user_agent: str | None) -> IssuedSession:
        refresh = generate_token()
        session = await self._sessions.create(user.id, hash_token(refresh), self._refresh_expiry(remember), remember, user_agent)
        access = create_access_token(str(user.id), str(session.id), self._settings)
        return IssuedSession(user, access, refresh, generate_token(), remember)

    async def register(self, payload: RegisterRequest, user_agent: str | None) -> IssuedSession:
        user = await self._users.create(payload.full_name, str(payload.email), await hash_password(payload.password))
        if payload.timezone and payload.timezone != user.preferences.timezone:
            user = await self._users.update(user.id, {"preferences.timezone": payload.timezone}) or user
        audit("register", user_id=str(user.id))
        return await self._issue(user, remember=False, user_agent=user_agent)

    async def login(self, email: str, password: str, remember: bool, user_agent: str | None) -> IssuedSession:
        user = await self._users.get_by_email(email)
        if not user:
            await verify_dummy_password(password)  # equalize timing with the "wrong password" path
            audit("login_failed", reason="unknown_email")
            raise InvalidCredentialsError()
        if not await verify_password(password, user.password_hash):
            audit("login_failed", user_id=str(user.id), reason="bad_password")
            raise InvalidCredentialsError()
        if not user.is_active:
            audit("login_failed", user_id=str(user.id), reason="inactive")
            raise AccountDisabledError()
        if password_needs_rehash(user.password_hash):
            await self._users.set_password_hash(user.id, await hash_password(password))
        audit("login_success", user_id=str(user.id), remember=remember)
        return await self._issue(user, remember, user_agent)

    async def refresh(self, refresh_token: str | None) -> IssuedSession:
        """Rotate the refresh token (old one stops working) and mint a new access token."""
        if not refresh_token:
            raise AuthenticationError()
        old_hash = hash_token(refresh_token)
        current = await self._sessions.get_active_by_token_hash(old_hash)
        if not current:
            raise AuthenticationError("Session expired. Please sign in again.")
        user = await self._users.get_by_id(current.user_id)
        if not user or not user.is_active:
            await self._sessions.revoke(current.id)
            raise AuthenticationError()
        new_refresh = generate_token()
        rotated = await self._sessions.rotate(old_hash, hash_token(new_refresh), self._refresh_expiry(current.remember))
        if not rotated:  # lost a race with another refresh using the same token
            raise AuthenticationError("Session expired. Please sign in again.")
        access = create_access_token(str(user.id), str(rotated.id), self._settings)
        return IssuedSession(user, access, new_refresh, generate_token(), current.remember)

    async def logout(self, refresh_token: str | None, session_id: str | None = None) -> None:
        if refresh_token:
            await self._sessions.revoke_by_token_hash(hash_token(refresh_token))
        if session_id:
            from bson import ObjectId
            if ObjectId.is_valid(session_id):
                await self._sessions.revoke(ObjectId(session_id))
