import secrets
from typing import Literal

from fastapi import Depends, HTTPException, Security
from fastapi.security import APIKeyHeader

from app.config import settings

admin_key_header = APIKeyHeader(name="X-Admin-Key", auto_error=False)


def matches(key: str, expected: str) -> bool:
    # compare_digest takes the same time for any wrong key, so timing reveals nothing.
    return bool(expected) and secrets.compare_digest(key.encode(), expected.encode())


def get_role(key: str | None = Security(admin_key_header)) -> Literal["admin", "demo"]:
    """Work out who is signed in. The demo key can look around but not change anything."""
    if not settings.admin_api_key:
        raise HTTPException(503, "Admin access is not configured")
    if key and matches(key, settings.admin_api_key):
        return "admin"
    if key and matches(key, settings.demo_admin_key):
        return "demo"
    raise HTTPException(401, "Invalid or missing admin key")


def require_admin(role: str = Depends(get_role)):
    """Allow the request only if it carries the real admin key."""
    if role != "admin":
        raise HTTPException(403, "Demo mode: changes aren't saved")
