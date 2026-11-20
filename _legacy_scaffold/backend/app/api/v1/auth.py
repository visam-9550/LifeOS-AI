from fastapi import APIRouter, Depends, HTTPException, Response, status
from pymongo.errors import DuplicateKeyError

from app.api.dependencies import repository
from app.core.config import get_settings
from app.core.security import create_session_token, hash_password, verify_password
from app.repositories import Repository
from app.schemas.auth import AuthResponse, LoginRequest, RegisterRequest, UserResponse

router = APIRouter(prefix="/auth", tags=["auth"])


def user_response(user: dict) -> UserResponse:
    return UserResponse(id=str(user["_id"]), full_name=user["full_name"], email=user["email"],
                        is_active=user["is_active"], is_verified=user["is_verified"])


def set_session(response: Response, user_id: str) -> None:
    settings = get_settings()
    response.set_cookie("session", create_session_token(user_id), httponly=True, secure=settings.cookie_secure,
                        samesite="lax", max_age=settings.session_ttl_seconds, path="/")


@router.post("/register", response_model=AuthResponse, status_code=201)
async def register(payload: RegisterRequest, response: Response, repo: Repository = Depends(repository)):
    if len(set(payload.password)) < 6:
        raise HTTPException(422, detail={"code": "weak_password", "message": "Use a more varied password."})
    try:
        user = await repo.create_user(payload.full_name, str(payload.email), hash_password(payload.password))
    except DuplicateKeyError:
        raise HTTPException(409, detail={"code": "email_exists", "message": "An account with this email already exists."})
    set_session(response, str(user["_id"]))
    return {"user": user_response(user)}


@router.post("/login", response_model=AuthResponse)
async def login(payload: LoginRequest, response: Response, repo: Repository = Depends(repository)):
    user = await repo.find_user_by_email(str(payload.email))
    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail={"code": "invalid_credentials", "message": "Email or password is incorrect."})
    set_session(response, str(user["_id"]))
    return {"user": user_response(user)}


@router.post("/logout", status_code=204)
async def logout(response: Response):
    response.delete_cookie("session", path="/")


@router.get("/me", response_model=UserResponse)
async def me(user=Depends(__import__("app.api.dependencies", fromlist=["current_user"]).current_user)):
    return user_response(user)

