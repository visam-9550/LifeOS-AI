from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core.database import Database
from app.core.errors import EmailAlreadyExistsError
from app.models.user import User
from app.utils.time import utcnow


def normalize_email(email: str) -> str:
    return email.strip().lower()


class UserRepository:
    def __init__(self, db: Database) -> None:
        self._col = db.users

    async def get_by_id(self, user_id: ObjectId) -> User | None:
        doc = await self._col.find_one({"_id": user_id})
        return User.model_validate(doc) if doc else None

    async def get_by_email(self, email: str) -> User | None:
        doc = await self._col.find_one({"email": normalize_email(email)})
        return User.model_validate(doc) if doc else None

    async def create(self, full_name: str, email: str, password_hash: str) -> User:
        now = utcnow()
        doc = {"full_name": full_name, "email": normalize_email(email), "password_hash": password_hash,
               "is_active": True, "is_verified": False, "preferences": {}, "created_at": now, "updated_at": now}
        try:
            result = await self._col.insert_one(doc)
        except DuplicateKeyError as exc:
            raise EmailAlreadyExistsError() from exc
        doc["_id"] = result.inserted_id
        return User.model_validate(doc)

    async def update(self, user_id: ObjectId, changes: dict) -> User | None:
        await self._col.update_one({"_id": user_id}, {"$set": {**changes, "updated_at": utcnow()}})
        return await self.get_by_id(user_id)

    async def set_password_hash(self, user_id: ObjectId, password_hash: str) -> None:
        await self._col.update_one({"_id": user_id}, {"$set": {"password_hash": password_hash, "updated_at": utcnow()}})
