from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app import supabase_auth
from app.auth import (
    ACCESS_COOKIE, User, check_demo_admin_allowed, clear_session_cookies, load_profile,
    optional_user, set_session_cookies,
)
from app.database import Database
from app.rate_limit import RateLimiter
from app.schemas import CurrentUser, LoginRequest, ProfileUpdate, RegisterRequest
from app.supabase_auth import AuthError, AuthUser

router = APIRouter(prefix="/api/auth", tags=["auth"])

TRY_LATER = "Too many attempts. Please wait a few minutes and try again."
# Guessing passwords: 10 tries per account every 15 minutes.
login_attempts = RateLimiter(10, 15 * 60, TRY_LATER)
# Accounts are created without email confirmation, so creating them is capped.
registrations = RateLimiter(30, 3600, "Sign-up is busy. Please try again later.")


def as_http(error: AuthError) -> HTTPException:
    return HTTPException(error.status, error.message)


@router.post("/login", response_model=CurrentUser)
def login(body: LoginRequest, response: Response, db: Database):
    login_attempts.hit(body.email)
    try:
        session = supabase_auth.sign_in(body.email, body.password)
    except AuthError as error:
        raise as_http(error)
    check_demo_admin_allowed(session.email)
    set_session_cookies(response, session)
    return load_profile(db, AuthUser(id=session.user_id, email=session.email))


@router.post("/register", response_model=CurrentUser, status_code=201)
def register(body: RegisterRequest, response: Response, db: Database):
    registrations.hit()
    try:
        # A database trigger creates the profile, always with the customer role.
        user_id = supabase_auth.create_user(body.email, body.password, body.full_name)
        session = supabase_auth.sign_in(body.email, body.password)
    except AuthError as error:
        raise as_http(error)
    db.execute(
        "update profiles set full_name = %s, phone = %s where id = %s",
        [body.full_name, body.phone, user_id],
    )
    set_session_cookies(response, session)
    return load_profile(db, AuthUser(id=session.user_id, email=session.email))


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    """Ends the session at Supabase and removes the cookies. Works even if signed out."""
    token = request.cookies.get(ACCESS_COOKIE)
    if token:
        supabase_auth.sign_out(token)
    clear_session_cookies(response)


@router.get("/session", response_model=CurrentUser | None)
def session(user: CurrentUser | None = Depends(optional_user)):
    """Who is signed in, or null. Unlike /me, being signed out isn't an error, so
    pages can check without the browser logging a failed request."""
    return user


@router.get("/me", response_model=CurrentUser)
def me(user: User):
    return user


@router.patch("/me", response_model=CurrentUser)
def update_me(body: ProfileUpdate, user: User, db: Database):
    db.execute(
        "update profiles set full_name = %s, phone = %s where id = %s",
        [body.full_name, body.phone, user.id],
    )
    return user.model_copy(update={"full_name": body.full_name, "phone": body.phone})
