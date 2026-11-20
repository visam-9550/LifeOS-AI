"""Identifier helpers: all references are stored as ObjectId and validated at the API boundary."""
from bson import ObjectId

from app.core.errors import InvalidIdentifierError


def parse_object_id(value: str) -> ObjectId:
    if not isinstance(value, str) or not ObjectId.is_valid(value):
        raise InvalidIdentifierError()
    return ObjectId(value)
