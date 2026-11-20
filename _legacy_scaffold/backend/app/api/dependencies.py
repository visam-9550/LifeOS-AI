from fastapi import Cookie, Depends, HTTPException, status

from app.core.database import get_database
from app.core.security import decode_session_token
from app.repositories import Repository


async def current_user(
    session: str | None = Cookie(default=None),
    database=Depends(get_database),
) -> dict:
    user_id = decode_session_token(session) if session else None
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail={"code": "unauthorized", "message": "Authentication required"})
    from bson import ObjectId
    if not ObjectId.is_valid(user_id):
        raise HTTPException(status_code=401, detail={"code": "unauthorized", "message": "Invalid session"})
    user = await database.users.find_one({"_id": ObjectId(user_id), "is_active": True})
    if not user:
        raise HTTPException(status_code=401, detail={"code": "unauthorized", "message": "Authentication required"})
    return user


def repository(database=Depends(get_database)) -> Repository:
    return Repository(database)

