"""Database models.

PRIVACY BY DESIGN — "dates, not documents":
There is deliberately no column anywhere in this schema for a passport
number, SEVIS ID, visa number, EAD number, or document image. A breach
of this database leaks dates, not identities. Do not add such fields.
"""

import enum
from datetime import date, datetime, timezone

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

DEFAULT_REMINDER_OFFSETS = "90,60,30,14,7,1"


class DocumentType(str, enum.Enum):
    passport = "passport"
    f1_visa = "f1_visa"
    i20_program_end = "i20_program_end"
    ead_card = "ead_card"
    drivers_license = "drivers_license"
    travel_signature = "travel_signature"
    custom = "custom"


class ReminderStatus(str, enum.Enum):
    pending = "pending"
    due = "due"
    sent = "sent"
    cancelled = "cancelled"
    # The student confirmed the renewal ("I renewed it"): the nagging
    # stops, but the row stays as history instead of being deleted.
    acknowledged = "acknowledged"


class FeedbackCategory(str, enum.Enum):
    # Pilot feedback (Phase E step 2): what confused a student, what
    # broke, an idea, or anything else. A closed set so the weekly
    # pilot review can count categories instead of re-reading free
    # text to find the pattern.
    confused = "confused"
    bug = "bug"
    idea = "idea"
    other = "other"


class ReminderChannel(str, enum.Enum):
    # Reminders are emailed when they come due (the default).
    email = "email"
    # No email is sent; due reminders wait in the dashboard instead.
    in_app = "in_app"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120), default="")
    hashed_password: Mapped[str] = mapped_column(String(255))
    # Comma-separated days-before-expiry, e.g. "90,60,30,14,7,1"
    reminder_offsets: Mapped[str] = mapped_column(
        String(80), default=DEFAULT_REMINDER_OFFSETS
    )
    # IANA timezone name (e.g. "America/Chicago"). The reminder
    # scheduler computes "today" in the student's own timezone, so a
    # reminder flips due on their local date — not the server's.
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    # Reminder preferences (Phase B step 4): which channel reminders
    # use, and an optional local quiet-hours window ("HH:MM" in the
    # student's own timezone) during which email delivery is deferred
    # to the next scheduler tick outside the window. Both quiet fields
    # are set together or both are null (no quiet hours).
    reminder_channel: Mapped[str] = mapped_column(
        String(20), default=ReminderChannel.email.value
    )
    quiet_start: Mapped[str | None] = mapped_column(String(5), nullable=True)
    quiet_end: Mapped[str | None] = mapped_column(String(5), nullable=True)
    # Bumped to invalidate every outstanding access token at once
    # (logout-everywhere, future password change). Access JWTs carry
    # the version they were minted with; deps.py rejects stale ones.
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    # TOTP MFA (Phase C step 6 remainder): the shared secret is stored
    # only between setup and disable; `totp_enabled` flips on only when
    # the student proves possession by confirming a valid code, and
    # `totp_last_step` records the newest spent time step so a code can
    # never be replayed inside its drift window. The secret is
    # credential material: it is never returned by /auth/me and never
    # included in the account export.
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    totp_enabled: Mapped[int] = mapped_column(Integer, default=0)
    totp_last_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    documents: Mapped[list["Document"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )
    reminders: Mapped[list["Reminder"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )
    password_reset_tokens: Mapped[list["PasswordResetToken"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )
    feedback: Mapped[list["Feedback"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )

    @property
    def offsets(self) -> list[int]:
        return sorted(
            {int(x) for x in self.reminder_offsets.split(",") if x.strip()},
            reverse=True,
        )


class Document(Base):
    """A tracked document: type + dates only. No identifiers, ever."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    type: Mapped[str] = mapped_column(String(40), index=True)
    label: Mapped[str] = mapped_column(String(120), default="")
    expiry_date: Mapped[date] = mapped_column(Date, index=True)
    issue_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    owner: Mapped[User] = relationship(back_populates="documents")
    reminders: Mapped[list["Reminder"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class Reminder(Base):
    """One scheduled nudge in the reminder outbox."""

    __tablename__ = "reminders"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    offset_days: Mapped[int] = mapped_column(Integer)
    remind_on: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(
        String(20), default=ReminderStatus.pending.value, index=True
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    owner: Mapped[User] = relationship(back_populates="reminders")
    document: Mapped[Document] = relationship(back_populates="reminders")


class Feedback(Base):
    """One pilot-feedback item from a student (Phase E step 2).

    Free text, but never a document number: the service layer runs
    the agent's document-number detector before a row is created, so
    a refused message is never stored. Feedback belongs to the
    student — it is exported with their account and deleted with it.
    """

    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    category: Mapped[str] = mapped_column(String(20), index=True)
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    owner: Mapped[User] = relationship(back_populates="feedback")


class RefreshToken(Base):
    """A revocable, rotating refresh token (only its hash is stored).

    The browser holds the raw token in an httpOnly cookie; the database
    holds a SHA-256 hash, so a database leak does not leak usable
    sessions. Each refresh revokes the presented token and issues a new
    one in the same family. Presenting an already-revoked token means
    possible theft, so the whole family is revoked.
    """

    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(
        String(64), unique=True, index=True
    )
    family_id: Mapped[str] = mapped_column(String(36), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    owner: Mapped[User] = relationship(back_populates="refresh_tokens")


class PasswordResetToken(Base):
    """A single-use, expiring password-reset token (hash only).

    Same storage discipline as RefreshToken: the raw token travels
    only in the emailed link; the database holds a SHA-256 hash, so a
    database leak hands out no usable reset links. Requesting a new
    link supersedes every still-unused one for the account, and a
    successful reset spends the token and revokes every session (see
    services/password_reset.py).
    """

    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(
        String(64), unique=True, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    owner: Mapped[User] = relationship(back_populates="password_reset_tokens")
