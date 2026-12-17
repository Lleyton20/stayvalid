"""Auth endpoints: register, login, demo, refresh, logout.

Session model: a 30-minute access JWT (frontend memory only) plus a
rotating refresh token in an httpOnly cookie (see services/sessions.py).
Cookie-authenticated endpoints (refresh, logout) additionally require
the X-StayValid-Client header — a custom header forces a CORS
preflight, which blocks cross-site form/fetch CSRF — on top of
SameSite=Lax.
"""

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import current_user
from ..models import User
from ..ratelimit import client_ip, limiter
from ..schemas import LoginIn, RegisterIn, TokenOut, UserOut
from ..security import create_access_token, hash_password, verify_dummy, verify_password
from ..services.demo import ensure_demo_user
from ..services.sessions import (
    issue_refresh_token,
    revoke_all_sessions,
    revoke_refresh_token,
    rotate_refresh_token,
)

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "stayvalid_refresh"


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        reminder_offsets=user.offsets,
        timezone=user.timezone or "UTC",
        reminder_channel=user.reminder_channel or "email",
        quiet_start=user.quiet_start,
        quiet_end=user.quiet_end,
    )


def _set_refresh_cookie(response: Response, raw: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        raw,
        max_age=settings.refresh_token_ttl_days * 24 * 60 * 60,
        path="/auth",
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
    )


def _session_out(db: Session, response: Response, user: User) -> TokenOut:
    _set_refresh_cookie(response, issue_refresh_token(db, user))
    response.headers["Cache-Control"] = "no-store"
    return TokenOut(
        access_token=create_access_token(user.id, user.token_version),
        user=_user_out(user),
    )


def _require_client_header(x_stayvalid_client: str | None) -> None:
    if x_stayvalid_client != "web":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Missing client header."
        )


@router.post("/register", response_model=TokenOut, status_code=201)
def register(
    payload: RegisterIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenOut:
    limiter.check(f"register:{client_ip(request)}", limit=5, window_seconds=3600)
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this email exists."
        )
    user = User(
        email=email,
        display_name=payload.display_name.strip(),
        hashed_password=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # Lost a registration race on the unique email index.
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this email exists."
        ) from None
    db.refresh(user)
    return _session_out(db, response, user)


@router.post("/login", response_model=TokenOut)
def login(
    payload: LoginIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenOut:
    ip = client_ip(request)
    limiter.check(f"login-ip:{ip}", limit=30, window_seconds=300)
    limiter.check(
        f"login:{ip}:{payload.email.lower()}", limit=10, window_seconds=300
    )
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None:
        verify_dummy(payload.password)  # equalize timing, no enumeration
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Invalid email or password."
        )
    if not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Invalid email or password."
        )
    return _session_out(db, response, user)


@router.post("/demo", response_model=TokenOut)
def demo_login(
    request: Request, response: Response, db: Session = Depends(get_db)
) -> TokenOut:
    if not settings.enable_demo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demo is disabled.")
    limiter.check(f"demo:{client_ip(request)}", limit=20, window_seconds=3600)
    return _session_out(db, response, ensure_demo_user(db))


@router.post("/refresh", response_model=TokenOut)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    x_stayvalid_client: str | None = Header(default=None),
) -> TokenOut:
    _require_client_header(x_stayvalid_client)
    limiter.check(f"refresh:{client_ip(request)}", limit=60, window_seconds=300)
    raw = request.cookies.get(REFRESH_COOKIE)
    rotated = rotate_refresh_token(db, raw) if raw else None
    if rotated is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Session expired. Log in again."
        )
    user, new_raw = rotated
    _set_refresh_cookie(response, new_raw)
    response.headers["Cache-Control"] = "no-store"
    return TokenOut(
        access_token=create_access_token(user.id, user.token_version),
        user=_user_out(user),
    )


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    x_stayvalid_client: str | None = Header(default=None),
) -> None:
    _require_client_header(x_stayvalid_client)
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        revoke_refresh_token(db, raw)
    response.delete_cookie(REFRESH_COOKIE, path="/auth")
    response.headers["Cache-Control"] = "no-store"


@router.post("/logout-all", status_code=204)
def logout_all(
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> None:
    revoke_all_sessions(db, user)
    response.delete_cookie(REFRESH_COOKIE, path="/auth")
    response.headers["Cache-Control"] = "no-store"


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> UserOut:
    return _user_out(user)
