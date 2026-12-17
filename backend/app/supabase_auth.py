"""A small client for Supabase Auth's REST API.

Passwords and tokens only travel between this backend and Supabase. The browser
gets its tokens in httpOnly cookies (see app/auth.py), so page scripts can't read them.
"""

import hashlib
import logging
import time
from dataclasses import dataclass

import httpx

from app.config import settings

logger = logging.getLogger("uvicorn.error")

TIMEOUT = httpx.Timeout(10.0)
# A checked token is trusted for this long before Supabase is asked again.
# Signing out removes it at once; tokens themselves expire after an hour.
CACHE_SECONDS = 60
CACHE_LIMIT = 1000


class AuthError(Exception):
    """Supabase refused the request. status is the HTTP status to answer with."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class Session:
    access_token: str
    refresh_token: str
    expires_in: int
    user_id: str
    email: str


@dataclass
class AuthUser:
    id: str
    email: str


def _url(path: str) -> str:
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise AuthError(503, "Sign-in is not configured on this server")
    return settings.supabase_url.rstrip("/") + "/auth/v1" + path


def _public_headers(token: str | None = None) -> dict:
    headers = {"apikey": settings.supabase_anon_key}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _admin_headers() -> dict:
    if not settings.supabase_service_role_key:
        raise AuthError(503, "Sign-up is not configured on this server")
    key = settings.supabase_service_role_key
    return {"apikey": key, "Authorization": f"Bearer {key}"}


def _send(method: str, path: str, headers: dict, **kwargs) -> httpx.Response:
    try:
        return httpx.request(method, _url(path), headers=headers, timeout=TIMEOUT, **kwargs)
    except httpx.HTTPError as error:
        logger.error("Supabase Auth is unreachable: %r", error)
        raise AuthError(503, "Sign-in is unavailable. Please try again shortly.") from error


def _session(response: httpx.Response) -> Session:
    data = response.json()
    return Session(
        access_token=data["access_token"],
        refresh_token=data["refresh_token"],
        expires_in=int(data.get("expires_in", 3600)),
        user_id=data["user"]["id"],
        email=data["user"]["email"],
    )


def _fail(response: httpx.Response, action: str):
    """Turn an unexpected Supabase answer into an error without leaking its details."""
    if response.status_code == 429:
        raise AuthError(429, "Too many attempts. Please wait a few minutes and try again.")
    logger.error("Supabase Auth %s failed: %s %s", action, response.status_code, response.text[:300])
    raise AuthError(502, "Sign-in is unavailable. Please try again shortly.")


def sign_in(email: str, password: str) -> Session:
    response = _send(
        "POST", "/token?grant_type=password", _public_headers(),
        json={"email": email, "password": password},
    )
    if response.status_code in (400, 401):
        # The same answer for a wrong email and a wrong password.
        raise AuthError(401, "Incorrect email or password")
    if response.status_code != 200:
        _fail(response, "sign-in")
    return _session(response)


def refresh(refresh_token: str) -> Session:
    response = _send(
        "POST", "/token?grant_type=refresh_token", _public_headers(),
        json={"refresh_token": refresh_token},
    )
    if response.status_code in (400, 401, 403):
        raise AuthError(401, "Your session has expired. Please sign in again.")
    if response.status_code != 200:
        _fail(response, "refresh")
    return _session(response)


_cache: dict[str, tuple[float, AuthUser]] = {}


def _cache_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def get_user(access_token: str) -> AuthUser:
    """Ask Supabase who owns this token. Raises AuthError(401) if it's invalid or expired."""
    key = _cache_key(access_token)
    cached = _cache.get(key)
    if cached and cached[0] > time.monotonic():
        return cached[1]

    response = _send("GET", "/user", _public_headers(access_token))
    if response.status_code in (401, 403):
        raise AuthError(401, "Your session has expired. Please sign in again.")
    if response.status_code != 200:
        _fail(response, "token check")
    data = response.json()
    user = AuthUser(id=data["id"], email=data["email"])

    if len(_cache) >= CACHE_LIMIT:
        _cache.clear()
    _cache[key] = (time.monotonic() + CACHE_SECONDS, user)
    return user


def sign_out(access_token: str) -> None:
    """Revoke the session's refresh tokens. Best effort: the cookies are cleared anyway."""
    _cache.pop(_cache_key(access_token), None)
    try:
        response = _send("POST", "/logout?scope=local", _public_headers(access_token))
        if response.status_code not in (200, 204, 401, 403):
            logger.warning("Supabase sign-out answered %s", response.status_code)
    except AuthError:
        pass


def create_user(email: str, password: str, full_name: str) -> str:
    """Create a confirmed account and return its id. Raises AuthError(409) if taken.

    Uses the admin API, so no confirmation email is sent: the free email service
    only allows a few a day. Registration is rate limited instead (routers/auth.py).
    """
    response = _send(
        "POST", "/admin/users", _admin_headers(),
        json={
            "email": email,
            "password": password,
            "email_confirm": True,
            "user_metadata": {"full_name": full_name},
        },
    )
    if response.status_code in (200, 201):
        return response.json()["id"]
    body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    code = body.get("error_code") or body.get("code")
    if response.status_code == 422 and code in ("email_exists", "user_already_exists"):
        raise AuthError(409, "An account with this email already exists")
    if response.status_code == 422 and code == "weak_password":
        raise AuthError(422, "Choose a stronger password")
    _fail(response, "sign-up")


def set_password(user_id: str, password: str) -> None:
    """Used by the demo account seed script."""
    response = _send(
        "PUT", f"/admin/users/{user_id}", _admin_headers(),
        json={"password": password, "email_confirm": True},
    )
    if response.status_code != 200:
        _fail(response, "password update")
