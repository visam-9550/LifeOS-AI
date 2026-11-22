"""Token encryption at rest.

Tokens are encrypted with Fernet (AES-128-CBC + HMAC). `EMAIL_ENCRYPTION_KEYS` holds one or more keys, comma separated: the FIRST encrypts
new values and ALL can decrypt, which is how a key is rotated (add the new key in front, re-encrypt, later drop the old one).
Without it a key is derived from SECRET_KEY: fine for development, and logged as a warning because rotating SECRET_KEY would then lock
every connection (users would simply reconnect).
"""
import base64
import hashlib
import logging

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import Settings

logger = logging.getLogger("lifeos.mail")


class CredentialDecryptionError(Exception):
    """The stored value cannot be decrypted with any configured key (key lost or rotated away)."""


def _derive(secret: str) -> bytes:
    return base64.urlsafe_b64encode(hashlib.sha256(b"lifeos-email-credentials:" + secret.encode()).digest())


class TokenCipher:
    def __init__(self, keys: list[bytes]) -> None:
        self._fernet = MultiFernet([Fernet(k) for k in keys])

    @classmethod
    def from_settings(cls, settings: Settings) -> "TokenCipher":
        raw = settings.email_encryption_keys.get_secret_value() if settings.email_encryption_keys else ""
        keys = [k.strip().encode() for k in raw.split(",") if k.strip()]
        if not keys:
            logger.warning("EMAIL_ENCRYPTION_KEYS is not set: email tokens are encrypted with a key derived from SECRET_KEY (development only).")
            keys = [_derive(settings.secret_key)]
        return cls(keys)

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode()).decode()

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode()).decode()
        except InvalidToken as exc:
            raise CredentialDecryptionError() from exc

    def rotate(self, token: str) -> str:
        """Re-encrypt a token under the PRIMARY (first) key. Used after adding a new key at the front of EMAIL_ENCRYPTION_KEYS."""
        try:
            return self._fernet.rotate(token.encode()).decode()
        except InvalidToken as exc:
            raise CredentialDecryptionError() from exc


def generate_key() -> str:
    return Fernet.generate_key().decode()
