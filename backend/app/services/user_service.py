from app.core.errors import AuthenticationError
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.user import UserUpdate


class UserService:
    def __init__(self, users: UserRepository) -> None:
        self._users = users

    async def update_profile(self, user: User, payload: UserUpdate) -> User:
        changes: dict = {}
        if payload.full_name is not None:
            changes["full_name"] = " ".join(payload.full_name.split())
        if payload.preferences is not None:
            for key, value in payload.preferences.model_dump(exclude_none=True).items():
                changes[f"preferences.{key}"] = value
        if not changes:
            return user
        updated = await self._users.update(user.id, changes)
        if not updated:
            raise AuthenticationError()
        return updated
