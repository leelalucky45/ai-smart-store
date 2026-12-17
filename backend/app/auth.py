import secrets
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Request, Response, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from app import supabase_auth
from app.config import settings
from app.database import Database
from app.schemas import CurrentUser
from app.supabase_auth import AuthError, AuthUser, Session

admin_key_header = APIKeyHeader(name="X-Admin-Key", auto_error=False)
bearer = HTTPBearer(auto_error=False, description="A Supabase access token")

# The session lives in two httpOnly cookies: page scripts can't read them, and the
# browser only sends them to /api. SameSite=Lax stops other sites from sending
# them with POST, PUT or DELETE requests (cross-site request forgery).
ACCESS_COOKIE = "sb_access"
REFRESH_COOKIE = "sb_refresh"
COOKIE_PATH = "/api"
REFRESH_MAX_AGE = 30 * 24 * 3600


def set_session_cookies(response: Response, session: Session) -> None:
    options = {"httponly": True, "secure": True, "samesite": "lax", "path": COOKIE_PATH}
    response.set_cookie(ACCESS_COOKIE, session.access_token, max_age=session.expires_in, **options)
    response.set_cookie(REFRESH_COOKIE, session.refresh_token, max_age=REFRESH_MAX_AGE, **options)


def clear_session_cookies(response: Response) -> None:
    for name in (ACCESS_COOKIE, REFRESH_COOKIE):
        response.delete_cookie(name, path=COOKIE_PATH, secure=True, httponly=True, samesite="lax")


def is_demo_admin(email: str) -> bool:
    return email.lower() == settings.demo_admin_email.lower()


def check_demo_admin_allowed(email: str) -> None:
    if is_demo_admin(email) and not settings.demo_admin_enabled:
        raise HTTPException(403, "The demo admin account is disabled on this server")


def load_profile(db, user: AuthUser) -> CurrentUser:
    """The user's profile, which holds their role. Created if it's missing."""
    select = "select id, full_name, phone, role from profiles where id = %s"
    profile = db.execute(select, [user.id]).fetchone()
    if profile is None:  # An account made before the profiles table existed.
        db.execute("insert into profiles (id) values (%s) on conflict do nothing", [user.id])
        profile = db.execute(select, [user.id]).fetchone()
    return CurrentUser(email=user.email, **profile)


def optional_user(
    request: Request,
    response: Response,
    db: Database,
    credentials: HTTPAuthorizationCredentials | None = Security(bearer),
) -> CurrentUser | None:
    """The signed-in user, or None. Accepts a Bearer token or the session cookies.

    An expired access cookie is renewed with the refresh cookie, so customers stay
    signed in. The role always comes from the database, never from the token.
    """
    token = credentials.credentials if credentials else request.cookies.get(ACCESS_COOKIE)
    refresh_token = None if credentials else request.cookies.get(REFRESH_COOKIE)
    if not token and not refresh_token:
        return None

    user = None
    if token:
        try:
            user = supabase_auth.get_user(token)
        except AuthError as error:
            if error.status != 401 or credentials:
                raise HTTPException(error.status, error.message)
    if user is None:
        try:
            session = supabase_auth.refresh(refresh_token or "")
        except AuthError as error:
            if error.status != 401:
                raise HTTPException(error.status, error.message)
            clear_session_cookies(response)  # Expired for good: sign out quietly.
            return None
        set_session_cookies(response, session)
        user = AuthUser(id=session.user_id, email=session.email)

    check_demo_admin_allowed(user.email)
    return load_profile(db, user)


def current_user(user: CurrentUser | None = Depends(optional_user)) -> CurrentUser:
    """Requires a signed-in user (customer or admin)."""
    if user is None:
        raise HTTPException(401, "Please sign in to continue")
    return user


User = Annotated[CurrentUser, Depends(current_user)]


def matches(key: str, expected: str) -> bool:
    # compare_digest takes the same time for any wrong key, so timing reveals nothing.
    return bool(expected) and secrets.compare_digest(key.encode(), expected.encode())


def get_role(
    key: str | None = Security(admin_key_header),
    user: CurrentUser | None = Depends(optional_user),
) -> Literal["admin", "demo"]:
    """Work out whether the caller is an admin.

    Either an admin account (signed in with Supabase Auth) or the admin key. The
    demo key can look around but not change anything.
    """
    if key:
        if not settings.admin_api_key:
            raise HTTPException(503, "Admin access is not configured")
        if matches(key, settings.admin_api_key):
            return "admin"
        if matches(key, settings.demo_admin_key):
            return "demo"
        raise HTTPException(401, "Invalid or missing admin key")
    if user is None:
        raise HTTPException(401, "Invalid or missing admin key")
    if user.role != "admin":
        raise HTTPException(403, "Only admins can do this")
    return "admin"


def require_admin(role: str = Depends(get_role)):
    """Allow the request only if it comes from a real admin."""
    if role != "admin":
        raise HTTPException(403, "Demo mode: changes aren't saved")


Admin = Depends(require_admin)
