from fastapi import APIRouter, Depends, Request, Response

from app.core.errors import AuthenticationError
from app.dependencies.auth import (client_ip, csrf_protect, current_user, get_container, rate_limit_by_ip)
from app.dependencies.container import Container
from app.models.user import User
from app.schemas.auth import AuthResponse, LoginRequest, RegisterRequest
from app.schemas.user import UserResponse
from app.services.auth_service import IssuedSession
from app.utils.cookies import REFRESH_COOKIE, clear_auth_cookies, set_auth_cookies

router = APIRouter(prefix="/auth", tags=["auth"])


def _respond(response: Response, container: Container, issued: IssuedSession) -> AuthResponse:
    set_auth_cookies(response, container.settings, access_token=issued.access_token, refresh_token=issued.refresh_token,
                     csrf_token=issued.csrf_token, remember=issued.remember)
    return AuthResponse(user=UserResponse.from_model(issued.user))


@router.post("/register", response_model=AuthResponse, status_code=201,
             dependencies=[Depends(rate_limit_by_ip("register"))])
async def register(payload: RegisterRequest, request: Request, response: Response,
                   container: Container = Depends(get_container)) -> AuthResponse:
    issued = await container.auth_service.register(payload, request.headers.get("user-agent"))
    return _respond(response, container, issued)


@router.post("/login", response_model=AuthResponse, dependencies=[Depends(rate_limit_by_ip("login"))])
async def login(payload: LoginRequest, request: Request, response: Response,
                container: Container = Depends(get_container)) -> AuthResponse:
    # Second bucket per target account slows distributed password guessing against one email.
    container.rate_limiter.check(f"login:email:{str(payload.email).lower()}", container.settings.rate_limit_login_per_minute)
    issued = await container.auth_service.login(str(payload.email), payload.password, payload.remember_me,
                                                request.headers.get("user-agent"))
    return _respond(response, container, issued)


@router.post("/refresh", response_model=AuthResponse, dependencies=[Depends(csrf_protect)])
async def refresh(request: Request, response: Response, container: Container = Depends(get_container)) -> AuthResponse:
    try:
        issued = await container.auth_service.refresh(request.cookies.get(REFRESH_COOKIE))
    except AuthenticationError:
        clear_auth_cookies(response, container.settings)  # stale cookies would otherwise keep looping the client
        raise
    return _respond(response, container, issued)


@router.post("/logout", status_code=204, dependencies=[Depends(csrf_protect)])
async def logout(request: Request, container: Container = Depends(get_container)) -> Response:
    from app.core.security import decode_access_token
    session_id = None
    token = request.cookies.get("access_token")
    if token:
        try:
            session_id = decode_access_token(token, container.settings).session_id
        except AuthenticationError:
            pass  # expired access token: the refresh cookie still identifies the session
    await container.auth_service.logout(request.cookies.get(REFRESH_COOKIE), session_id)
    response = Response(status_code=204)
    clear_auth_cookies(response, container.settings)
    return response


@router.get("/me", response_model=UserResponse)
async def me(user: User = Depends(current_user)) -> UserResponse:
    return UserResponse.from_model(user)
