from fastapi import APIRouter, Depends

from app.dependencies.auth import current_user, get_container
from app.dependencies.container import Container
from app.models.user import User
from app.schemas.user import UserResponse, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserResponse)
async def get_me(user: User = Depends(current_user)) -> UserResponse:
    return UserResponse.from_model(user)


@router.patch("/me", response_model=UserResponse)
async def update_me(payload: UserUpdate, user: User = Depends(current_user),
                    container: Container = Depends(get_container)) -> UserResponse:
    return UserResponse.from_model(await container.user_service.update_profile(user, payload))
