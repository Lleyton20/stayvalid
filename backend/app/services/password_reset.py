"""Password reset (Phase C step 6): request a link, spend it once.

Flow and the reasoning behind each choice:

- ``POST /auth/password-reset/request`` answers identically whether
  or not the email has an account (and burns a dummy Argon2 verify for
  unknown emails, like login), so the endpoint cannot be used to
  enumerate registered students.
- The raw token exists only in the emailed link. The database stores
  a SHA-256 hash — the same discipline as refresh tokens — so a
  database leak hands out no usable reset links.
- The link carries the token in the URL *fragment*
  (``/#reset=<token>``): fragments are never sent to a server, so the
  token stays out of server and proxy logs.
- One live link per account: a new request supersedes every unused
  token, and a token is single-use with a short expiry
  (``STAYVALID_PASSWORD_RESET_TTL_MINUTES``, default 60).
- A successful reset revokes every session (all refresh tokens plus a
  token-version bump that kills outstanding access JWTs): a reset is
  exactly the moment an account may be compromised, so every other
  device must log in again with the new password.

Delivery goes through a small mailer protocol. With
``STAYVALID_NOTIFIER=email`` the link is sent over the configured SMTP
(the same settings as reminder email). Otherwise a console mailer
prints the link locally — the development/demo path, like Django's
console email backend. In production the console mailer refuses: a
reset link must never be written to production logs. A delivery
failure never changes the API response and never leaks the token into
a log line — only the failure is counted.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Protocol

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import settings as default_settings
from ..models import PasswordResetToken, User
from ..security import hash_password, hash_refresh_token, new_refresh_token
from .notifier import EmailNotifier
from .sessions import revoke_all_sessions

logger = logging.getLogger("stayvalid.password_reset")

RESET_SUBJECT = "Reset your StayValid password"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    """SQLite returns naive datetimes; treat stored values as UTC."""
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def build_reset_link(base_url: str, raw_token: str) -> str:
    return f"{base_url.rstrip('/')}/#reset={raw_token}"


class ResetMailer(Protocol):
    def send_reset(self, *, to_email: str, reset_link: str) -> None:
        ...


class ConsoleResetMailer:
    """Prints the reset link locally (development/demo only)."""

    def __init__(self, *, is_production: bool = False) -> None:
        self._is_production = is_production

    def send_reset(self, *, to_email: str, reset_link: str) -> None:
        if self._is_production:
            raise RuntimeError(
                "Password reset email is not configured: set "
                "STAYVALID_NOTIFIER=email with SMTP settings so reset "
                "links are emailed, never printed to production logs."
            )
        print(f"[StayValid password reset] {reset_link}")


class SmtpResetMailer:
    """Sends the reset link through the reminder SMTP configuration."""

    def __init__(self, notifier: EmailNotifier) -> None:
        self._notifier = notifier

    def send_reset(self, *, to_email: str, reset_link: str) -> None:
        body = (
            "Someone asked to reset the password for this StayValid "
            "account.\n\n"
            f"Reset your password: {reset_link}\n\n"
            "The link works once and expires soon. If you did not ask "
            "for this, you can ignore this email — your password has "
            "not changed.\n"
        )
        self._notifier.notify(
            to_email=to_email, subject=RESET_SUBJECT, body=body
        )


def get_reset_mailer(settings=None) -> ResetMailer:
    """Build the mailer selected by configuration.

    ``email`` requires the SMTP settings and fails fast when they are
    missing (mirroring ``get_notifier``) — it never falls back to
    pretending a reset email was sent.
    """
    if settings is None:
        settings = default_settings
    kind = (settings.notifier or "console").strip().lower()
    if kind == "email":
        if not settings.smtp_host or not settings.smtp_from:
            raise RuntimeError(
                "STAYVALID_NOTIFIER=email requires STAYVALID_SMTP_HOST "
                "and STAYVALID_SMTP_FROM to be set."
            )
        return SmtpResetMailer(
            EmailNotifier(
                host=settings.smtp_host,
                port=settings.smtp_port,
                username=settings.smtp_username,
                password=settings.smtp_password,
                from_email=settings.smtp_from,
                use_starttls=settings.smtp_use_starttls,
                max_attempts=settings.email_max_attempts,
            )
        )
    if kind == "console":
        return ConsoleResetMailer(is_production=settings.is_production)
    raise RuntimeError(f"Unknown STAYVALID_NOTIFIER value: {kind!r}")


def _supersede_unused(db: Session, user_id: int) -> None:
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user_id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=_now())
    )


def request_password_reset(
    db: Session, email: str, mailer: ResetMailer, settings=None
) -> bool:
    """Create + deliver a reset token if the account exists.

    Returns True when a token was created. Delivery failures are
    logged (count only — never the recipient or the link) and do not
    propagate: the caller's response must stay identical either way.
    """
    if settings is None:
        settings = default_settings
    user = db.scalar(select(User).where(User.email == email.lower()))
    if user is None:
        return False
    _supersede_unused(db, user.id)
    raw = new_refresh_token()
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_refresh_token(raw),
            expires_at=_now()
            + timedelta(minutes=settings.password_reset_ttl_minutes),
        )
    )
    db.commit()
    link = build_reset_link(settings.app_base_url, raw)
    try:
        mailer.send_reset(to_email=user.email, reset_link=link)
    except Exception:  # delivery must never change the API response
        logger.warning("password reset delivery failed")
    return True


def confirm_password_reset(
    db: Session, raw_token: str, new_password: str
) -> User | None:
    """Spend a reset token and set the new password, or return None.

    Every failure — unknown, used, superseded, or expired token —
    returns the same None so the endpoint answers with one generic
    message. On success the token is spent, every other outstanding
    token for the account is superseded, and all sessions are revoked.
    """
    row = db.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == hash_refresh_token(raw_token)
        )
    )
    if row is None or row.used_at is not None:
        return None
    if _aware(row.expires_at) <= _now():
        row.used_at = _now()
        db.commit()
        return None
    user = db.get(User, row.user_id)
    if user is None:
        return None
    user.hashed_password = hash_password(new_password)
    row.used_at = _now()
    _supersede_unused(db, user.id)
    db.commit()
    revoke_all_sessions(db, user)
    return user
