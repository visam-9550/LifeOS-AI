"""Password hashing (Argon2id), access tokens (JWT), refresh/CSRF token helpers."""
import asyncio
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import Settings
from app.core.errors import AuthenticationError, TokenExpiredError

# argon2-cffi's PasswordHasher defaults to Argon2id with RFC 9106 low-memory parameters.
_hasher = PasswordHasher()
# Verified against when a user is unknown so login timing does not reveal account existence.
_DUMMY_HASH = _hasher.hash("lifeos-timing-equalizer")


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hasher.hash, password)  # CPU-heavy: keep off the event loop


async def verify_password(password: str, password_hash: str) -> bool:
    def _verify() -> bool:
        try:
            return _hasher.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False
    return await asyncio.to_thread(_verify)


async def verify_dummy_password(password: str) -> None:
    await verify_password(password, _DUMMY_HASH)


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


@dataclass(frozen=True)
class AccessClaims:
    user_id: str
    session_id: str


def create_access_token(user_id: str, session_id: str, settings: Settings) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": user_id, "sid": session_id, "typ": "access", "iat": now,
               "exp": now + timedelta(minutes=settings.access_token_ttl_minutes)}
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str, settings: Settings) -> AccessClaims:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"],
                             options={"require": ["exp", "sub", "sid"]})
    except jwt.ExpiredSignatureError as exc:
        raise TokenExpiredError() from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid session.") from exc
    if payload.get("typ") != "access":
        raise AuthenticationError("Invalid session.")
    return AccessClaims(user_id=str(payload["sub"]), session_id=str(payload["sid"]))


def generate_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    """Refresh tokens are stored hashed so a database leak does not yield usable sessions."""
    return hashlib.sha256(token.encode()).hexdigest()


def tokens_match(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(a.encode(), b.encode())
