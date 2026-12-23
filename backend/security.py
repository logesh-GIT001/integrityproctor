"""Admin login, session tokens and signed media links.

Settings (environment variables):
  ADMIN_USERNAME  defaults to "admin"
  ADMIN_PASSWORD  required, at least 12 characters; without it the admin area stays locked
  SECRET_KEY      signs sessions and media links; if unset, a random key is used
                  and everyone is signed out when the server restarts
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from typing import Optional

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

SESSION_SECONDS = 8 * 3600
MIN_PASSWORD_LENGTH = 12
MAX_FAILURES = 10
FAILURE_WINDOW_SECONDS = 5 * 60

_secret = (os.getenv("SECRET_KEY") or secrets.token_hex(32)).encode()
_failures: dict[str, list[float]] = {}
_failures_lock = threading.Lock()
_bearer = HTTPBearer(auto_error=False)


def _admin_username() -> str:
    return os.getenv("ADMIN_USERNAME") or "admin"


def _admin_password() -> Optional[str]:
    password = os.getenv("ADMIN_PASSWORD") or ""
    return password if len(password) >= MIN_PASSWORD_LENGTH else None


def _sign(purpose: str, message: str) -> str:
    # The purpose keeps a media signature from being usable as a session, and vice versa.
    digest = hmac.new(_secret, f"{purpose}:{message}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def verify_admin_password(password: str) -> bool:
    expected = _admin_password()
    return expected is not None and _same(password, expected)


def login(username: str, password: str, client: str) -> dict:
    if _admin_password() is None:
        raise HTTPException(
            status_code=503,
            detail=f"Admin login is not configured. Set ADMIN_PASSWORD ({MIN_PASSWORD_LENGTH}+ characters) on the server.",
        )
    now = time.time()
    with _failures_lock:
        recent = [t for t in _failures.get(client, []) if now - t < FAILURE_WINDOW_SECONDS]
        if len(recent) >= MAX_FAILURES:
            raise HTTPException(status_code=429, detail="Too many attempts. Try again in a few minutes.")
        user_ok = _same(username, _admin_username())
        password_ok = verify_admin_password(password)
        if not (user_ok and password_ok):
            _failures[client] = recent + [now]
            raise HTTPException(status_code=401, detail="Incorrect username or password.")
        _failures.pop(client, None)

    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": username, "exp": int(now) + SESSION_SECONDS}).encode()
    ).decode().rstrip("=")
    return {"token": f"{payload}.{_sign('session', payload)}", "expires_in": SESSION_SECONDS}


def _valid_session(token: str) -> bool:
    payload, _, signature = token.partition(".")
    if not signature or not _same(signature, _sign("session", payload)):
        return False
    try:
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return data["exp"] > time.time() and data["sub"] == _admin_username()
    except (ValueError, KeyError, TypeError):
        return False


def is_admin(credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer)) -> bool:
    return credentials is not None and _admin_password() is not None and _valid_session(credentials.credentials)


def require_admin(admin: bool = Depends(is_admin)) -> None:
    if not admin:
        raise HTTPException(status_code=401, detail="Admin sign-in required.", headers={"WWW-Authenticate": "Bearer"})


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def media_url(key: str) -> str:
    """A link that works for one to two hours, for <img> and <audio> tags.

    The expiry is rounded to the hour so polling does not change the URL each time.
    """
    expires = (int(time.time()) // 3600 + 2) * 3600
    return f"/media/{key}?expires={expires}&signature={_sign('media', f'{key}:{expires}')}"


def valid_media_signature(key: str, expires: int, signature: str) -> bool:
    return expires > time.time() and _same(signature, _sign("media", f"{key}:{expires}"))
