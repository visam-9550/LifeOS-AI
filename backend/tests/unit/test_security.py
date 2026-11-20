import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from pydantic import ValidationError

from app.core.errors import AuthenticationError, TokenExpiredError
from app.core.security import (create_access_token, decode_access_token, hash_password, hash_token,
                               password_needs_rehash, verify_password)
from app.schemas.auth import RegisterRequest
from tests.conftest import STRONG_PASSWORD, make_settings


async def test_password_is_hashed_with_argon2id_and_verifies():
    hashed = await hash_password(STRONG_PASSWORD)
    assert hashed.startswith("$argon2id$")
    assert STRONG_PASSWORD not in hashed
    assert await verify_password(STRONG_PASSWORD, hashed)
    assert not await verify_password("wrong-Passw0rd!", hashed)
    assert not password_needs_rehash(hashed)


async def test_verify_password_rejects_garbage_hash():
    assert not await verify_password("x", "not-a-hash")


def test_access_token_round_trip_and_tamper_detection():
    settings = make_settings()
    token = create_access_token("507f1f77bcf86cd799439011", "507f1f77bcf86cd799439012", settings)
    claims = decode_access_token(token, settings)
    assert (claims.user_id, claims.session_id) == ("507f1f77bcf86cd799439011", "507f1f77bcf86cd799439012")
    with pytest.raises(AuthenticationError):
        decode_access_token(token[:-2] + "xx", settings)
    with pytest.raises(AuthenticationError):
        decode_access_token(token, make_settings(secret_key="another-secret-key-that-is-32-chars-long"))


def test_expired_access_token_is_distinguished():
    settings = make_settings()
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    token = jwt.encode({"sub": "u", "sid": "s", "typ": "access", "exp": past}, settings.secret_key, algorithm="HS256")
    with pytest.raises(TokenExpiredError):
        decode_access_token(token, settings)


def test_token_with_wrong_type_or_alg_none_is_rejected():
    settings = make_settings()
    exp = datetime.now(timezone.utc) + timedelta(minutes=5)
    wrong_type = jwt.encode({"sub": "u", "sid": "s", "typ": "refresh", "exp": exp}, settings.secret_key, algorithm="HS256")
    with pytest.raises(AuthenticationError):
        decode_access_token(wrong_type, settings)
    unsigned = jwt.encode({"sub": "u", "sid": "s", "typ": "access", "exp": exp}, None, algorithm="none")
    with pytest.raises(AuthenticationError):
        decode_access_token(unsigned, settings)


def test_refresh_tokens_are_stored_hashed():
    assert hash_token("abc") != "abc" and len(hash_token("abc")) == 64


@pytest.mark.parametrize("password,fragment", [
    ("Sh0rt!a", "at least 10"), ("alllowercase1!", "uppercase and lowercase"), ("NoDigitsHere!!", "number"),
    ("NoSymbols12345", "symbol"),
])
def test_weak_passwords_rejected(password, fragment):
    with pytest.raises(ValidationError) as exc:
        RegisterRequest(full_name="Al Ice", email="al@example.com", password=password, confirm_password=password)
    assert fragment in str(exc.value)


def test_password_mismatch_and_email_in_password_rejected():
    with pytest.raises(ValidationError, match="do not match"):
        RegisterRequest(full_name="Al Ice", email="al@example.com", password=STRONG_PASSWORD, confirm_password="Different1!x")
    with pytest.raises(ValidationError, match="email name"):
        RegisterRequest(full_name="Al Ice", email="alexander@example.com", password="Alexander#2024!", confirm_password="Alexander#2024!")
