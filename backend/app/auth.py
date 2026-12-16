import secrets

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from app.config import settings

admin_key_header = APIKeyHeader(name="X-Admin-Key", auto_error=False)


def require_admin(key: str | None = Security(admin_key_header)):
    """Allow the request only if it carries the correct admin key."""
    if not settings.admin_api_key:
        raise HTTPException(503, "Admin access is not configured")
    # compare_digest takes the same time for any wrong key, so timing reveals nothing.
    if not key or not secrets.compare_digest(
        key.encode(), settings.admin_api_key.encode()
    ):
        raise HTTPException(401, "Invalid or missing admin key")
