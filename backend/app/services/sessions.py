"""Refresh-token sessions: issue, rotate, revoke.

Design (the standard OAuth refresh-rotation pattern, kept small):
- Raw refresh token lives only in an httpOnly cookie in the browser.
- The database stores a SHA-256 hash, an expiry, and a family id.
- Every refresh revokes the presented token and issues a successor in
  the same family, so each token is single-use.
- Presenting an already-revoked token is treated as possible theft:
  the entire family is revoked and the user must log in again.
- Logout revokes the family; logout-everywhere also bumps the user's
  token_version, instantly invalidating outstanding access JWTs.
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import settings
from ..models import RefreshToken, User
from ..security import hash_refresh_token, new_refresh_token


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    """SQLite returns naive datetimes; treat stored values as UTC."""
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def issue_refresh_token(
    db: Session, user: User, family_id: str | None = None
) -> str:
    raw = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(raw),
            family_id=family_id or uuid.uuid4().hex,
            expires_at=_now()
            + timedelta(days=settings.refresh_token_ttl_days),
        )
    )
    db.commit()
    return raw


def _revoke_family(db: Session, family_id: str) -> None:
    db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.family_id == family_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=_now())
    )
    db.commit()


def rotate_refresh_token(db: Session, raw: str) -> tuple[User, str] | None:
    """Exchange a refresh token for (user, new raw token), or None."""
    row = db.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_refresh_token(raw)
        )
    )
    if row is None:
        return None
    if row.revoked_at is not None:
        # Reuse of a single-use token: assume theft, kill the family.
        _revoke_family(db, row.family_id)
        return None
    if _aware(row.expires_at) <= _now():
        row.revoked_at = _now()
        db.commit()
        return None
    user = db.get(User, row.user_id)
    if user is None:
        return None
    row.revoked_at = _now()
    db.commit()
    return user, issue_refresh_token(db, user, family_id=row.family_id)


def revoke_refresh_token(db: Session, raw: str) -> None:
    """Logout: revoke the whole family the presented token belongs to."""
    row = db.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_refresh_token(raw)
        )
    )
    if row is not None:
        _revoke_family(db, row.family_id)


def revoke_all_sessions(db: Session, user: User) -> None:
    """Logout everywhere: kill refresh tokens + outstanding access JWTs."""
    db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user.id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=_now())
    )
    user.token_version += 1
    db.commit()
