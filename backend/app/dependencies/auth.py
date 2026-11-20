"""Request-scoped dependencies: container access, authenticated user, CSRF and rate limits."""
from bson import ObjectId
from fastapi import Depends, Request

from app.core.errors import AccountDisabledError, AuthenticationError, CSRFError
from app.core.security import decode_access_token, tokens_match
from app.dependencies.container import Container
from app.models.user import User
from app.utils.cookies import ACCESS_COOKIE, CSRF_COOKIE

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def get_container(request: Request) -> Container:
    return request.app.state.container


async def csrf_protect(request: Request) -> None:
    """Double-submit check: the X-CSRF-Token header must equal the csrf_token cookie."""
    if request.method in UNSAFE_METHODS:
        if not tokens_match(request.cookies.get(CSRF_COOKIE), request.headers.get("x-csrf-token")):
            raise CSRFError()


async def current_user(request: Request, container: Container = Depends(get_container)) -> User:
    """Identify the caller from the signed access cookie ONLY. Any user_id in a request body/query is ignored."""
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise AuthenticationError()  # no session cookie => plain 401 (lets clients detect "logged out")
    await csrf_protect(request)  # every cookie-authenticated mutating route is CSRF-protected by default
    claims = decode_access_token(token, container.settings)
    if not ObjectId.is_valid(claims.user_id) or not ObjectId.is_valid(claims.session_id):
        raise AuthenticationError("Invalid session.")
    if not await container.sessions.get_active(ObjectId(claims.session_id)):
        raise AuthenticationError("Session ended. Please sign in again.")  # e.g. logged out elsewhere
    user = await container.users.get_by_id(ObjectId(claims.user_id))
    if not user:
        raise AuthenticationError()
    if not user.is_active:
        raise AccountDisabledError()
    request.state.session_id = claims.session_id
    return user


def client_ip(request: Request) -> str:
    # Behind a reverse proxy configure uvicorn --proxy-headers / forwarded-allow-ips so this is the real client.
    return request.client.host if request.client else "unknown"


def rate_limit_by_ip(name: str):
    async def dependency(request: Request, container: Container = Depends(get_container)) -> None:
        limit = getattr(container.settings, f"rate_limit_{name}_per_minute")
        container.rate_limiter.check(f"{name}:ip:{client_ip(request)}", limit)
    return dependency


def rate_limit_by_user(name: str):
    async def dependency(user: User = Depends(current_user), container: Container = Depends(get_container)) -> None:
        limit = getattr(container.settings, f"rate_limit_{name}_per_minute")
        container.rate_limiter.check(f"{name}:user:{user.id}", limit)
    return dependency
