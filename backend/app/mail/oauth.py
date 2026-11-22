"""OAuth helper rules shared by every provider: state, PKCE, safe redirects. Pure functions, no I/O."""
import base64
import hashlib
import secrets
from urllib.parse import urlparse

DEFAULT_RETURN = "/learning"  # overridden by the caller; kept relative on purpose


def new_state() -> tuple[str, str]:
    """(raw state for the URL, its SHA-256 for storage). Only the hash is stored, so a database leak cannot be replayed."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_state(raw)


def hash_state(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def pkce_pair() -> tuple[str, str]:
    """(code_verifier, S256 code_challenge). RFC 7636: 43-128 unreserved characters."""
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def safe_return_to(value: str | None, default: str = "/email") -> str:
    """Only a same-site RELATIVE path may be redirected to after connecting: never another host (open-redirect safe)."""
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value or "\n" in value or "\r" in value:
        return default
    parsed = urlparse(value)
    if parsed.scheme or parsed.netloc:
        return default
    return value[:200]


def redirect_uri_is_valid(uri: str) -> bool:
    """The configured redirect URI must be an absolute http(s) URL without a fragment (Google requires exact matches; https in production)."""
    p = urlparse(uri)
    return p.scheme in ("http", "https") and bool(p.netloc) and not p.fragment
