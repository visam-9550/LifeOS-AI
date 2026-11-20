"""Auth cookie helpers.

access_token   HttpOnly, path=/                 (short-lived JWT)
refresh_token  HttpOnly, path=/api/v1/auth      (opaque, rotated; only sent to auth endpoints)
csrf_token     readable by JS (double-submit)   (frontend echoes it in X-CSRF-Token)
logged_in      readable hint cookie "1"         (lets Next middleware redirect; grants nothing)
All are SameSite=Lax; Secure is controlled by COOKIE_SECURE.
"""
from fastapi import Response

from app.core.config import Settings

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
CSRF_COOKIE = "csrf_token"
HINT_COOKIE = "logged_in"
REFRESH_PATH = "/api/v1/auth"


def set_auth_cookies(response: Response, settings: Settings, *, access_token: str, refresh_token: str,
                     csrf_token: str, remember: bool) -> None:
    # Without "remember me" cookies are browser-session cookies (no max_age); the server-side
    # refresh session additionally expires after refresh_ttl_hours_session.
    refresh_age = settings.refresh_ttl_days_remember * 86400 if remember else None
    common = {"secure": settings.cookie_secure, "samesite": "lax", "domain": settings.cookie_domain}
    response.set_cookie(ACCESS_COOKIE, access_token, httponly=True, path="/",
                        max_age=settings.access_token_ttl_minutes * 60 if remember else None, **common)
    response.set_cookie(REFRESH_COOKIE, refresh_token, httponly=True, path=REFRESH_PATH, max_age=refresh_age, **common)
    response.set_cookie(CSRF_COOKIE, csrf_token, httponly=False, path="/", max_age=refresh_age, **common)
    response.set_cookie(HINT_COOKIE, "1", httponly=False, path="/", max_age=refresh_age, **common)


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    for name, path in ((ACCESS_COOKIE, "/"), (REFRESH_COOKIE, REFRESH_PATH), (CSRF_COOKIE, "/"), (HINT_COOKIE, "/")):
        response.delete_cookie(name, path=path, domain=settings.cookie_domain)
