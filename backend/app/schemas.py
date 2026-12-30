"""API schemas.

Every input model forbids unknown fields: a client literally cannot
send `passport_number` or `sevis_id` — the API rejects it with 422.
Free-text fields reject long digit runs so document numbers can't be
smuggled into notes either.
"""

import re
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .models import DocumentType
from .services.reminders import ALLOWED_OFFSETS

_LONG_DIGITS = re.compile(r"\d{7,}")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
# Tiny denylist of the most-guessed passwords; length does the real work.
_COMMON_PASSWORDS = {
    "password", "password123", "1234567890", "qwerty123", "letmein123",
    "stayvalid", "student123", "iloveyou", "admin12345",
}
MIN_YEAR, MAX_YEAR = 2000, 2100


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _reject_document_numbers(value: str | None) -> str | None:
    if value and _CONTROL_CHARS.search(value):
        raise ValueError("Control characters are not allowed.")
    # Strip common separators so "123 456 789", "123-456-789" and
    # "123.456.789" can't slip a document number past the digit check.
    cleaned = re.sub(r"[\s\-.()/]", "", value) if value else value
    if cleaned and _LONG_DIGITS.search(cleaned):
        raise ValueError(
            "Do not enter document numbers. StayValid stores dates, "
            "not documents."
        )
    return value


def _reject_common_password(value: str) -> str:
    if value.lower() in _COMMON_PASSWORDS:
        raise ValueError("That password is too common. Choose another.")
    return value


class RegisterIn(StrictModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    display_name: str = Field(default="", max_length=120)

    _no_numbers_name = field_validator("display_name")(
        _reject_document_numbers
    )

    _password_strength = field_validator("password")(_reject_common_password)


class PasswordResetRequestIn(StrictModel):
    """Ask for a reset link. The response is identical whether or not
    the email has an account — this endpoint must never enumerate."""

    email: EmailStr


class PasswordResetConfirmIn(StrictModel):
    """Spend a reset token. The new password follows exactly the same
    rules as at registration (length + common-password denylist)."""

    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=10, max_length=128)

    _password_strength = field_validator("new_password")(
        _reject_common_password
    )


class LoginIn(StrictModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class AccountDeleteIn(StrictModel):
    """Deleting an account requires re-proving the password."""

    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: int
    email: str
    display_name: str
    reminder_offsets: list[int]
    timezone: str = "UTC"
    reminder_channel: str = "email"
    quiet_start: str | None = None
    quiet_end: str | None = None
    # Whether TOTP MFA is active. The secret itself is never exposed.
    mfa_enabled: bool = False


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class MfaCodeIn(StrictModel):
    """A 6-digit authenticator code. Anything else is a 422 before it
    reaches the verifier."""

    code: str = Field(min_length=6, max_length=6)

    @field_validator("code")
    @classmethod
    def _digits_only(cls, value: str) -> str:
        if not value.isdigit():
            raise ValueError("Enter the 6-digit code from your authenticator app.")
        return value


class MfaVerifyIn(MfaCodeIn):
    """Exchange a login challenge + a fresh code for a real session."""

    challenge_token: str = Field(min_length=1, max_length=4096)


class MfaSetupOut(BaseModel):
    secret: str
    otpauth_uri: str


class LoginOut(BaseModel):
    """Login either completes (access token + user) or, when MFA is
    enabled, returns only a single-purpose challenge to exchange at
    /auth/mfa/verify — no session exists until the code checks out."""

    access_token: str | None = None
    token_type: str = "bearer"
    user: UserOut | None = None
    mfa_required: bool = False
    challenge_token: str | None = None


class DocumentIn(StrictModel):
    type: DocumentType
    label: str = Field(default="", max_length=120)
    expiry_date: date
    issue_date: date | None = None
    notes: str | None = Field(default=None, max_length=500)

    _no_numbers_label = field_validator("label")(_reject_document_numbers)
    _no_numbers_notes = field_validator("notes")(_reject_document_numbers)

    @field_validator("expiry_date", "issue_date")
    @classmethod
    def sane_year(cls, value: date | None) -> date | None:
        if value is not None and not (MIN_YEAR <= value.year <= MAX_YEAR):
            raise ValueError(f"Year must be between {MIN_YEAR} and {MAX_YEAR}.")
        return value

    @model_validator(mode="after")
    def dates_make_sense(self) -> "DocumentIn":
        today = date.today()
        if self.issue_date is not None:
            if self.issue_date > today:
                raise ValueError("Issue date cannot be in the future.")
            if self.expiry_date <= self.issue_date:
                raise ValueError("Expiry date must be after the issue date.")
        return self


class DocumentOut(BaseModel):
    id: int
    type: str
    label: str
    expiry_date: date
    issue_date: date | None
    notes: str | None
    status: str
    days_remaining: int
    next_reminder_on: date | None


class ReminderOut(BaseModel):
    id: int
    document_id: int
    document_label: str
    offset_days: int
    remind_on: date
    status: str


class ReminderSettingsIn(StrictModel):
    offsets: list[int] = Field(min_length=1, max_length=12)

    @field_validator("offsets")
    @classmethod
    def allowed(cls, value: list[int]) -> list[int]:
        bad = [o for o in value if o not in ALLOWED_OFFSETS]
        if bad:
            raise ValueError(f"Offsets must be chosen from {list(ALLOWED_OFFSETS)}.")
        return sorted(set(value), reverse=True)


class TimezoneSettingsIn(StrictModel):
    timezone: str = Field(min_length=1, max_length=64)

    @field_validator("timezone")
    @classmethod
    def known_iana_name(cls, value: str) -> str:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            raise ValueError(
                "Timezone must be a valid IANA name, e.g. "
                "'America/Chicago' or 'UTC'."
            ) from None
        return value


_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ReminderPreferencesIn(StrictModel):
    """Channel choice + quiet hours (Phase B step 4).

    Quiet hours are "HH:MM" local times in the student's own timezone;
    the pair must be set together (or both null for no quiet hours),
    and equal start/end is rejected — a zero-length window would be a
    silent "never email me" the student did not ask for.
    """

    channel: str = Field(pattern=r"^(email|in_app)$")
    quiet_start: str | None = None
    quiet_end: str | None = None

    @field_validator("quiet_start", "quiet_end")
    @classmethod
    def hhmm(cls, value: str | None) -> str | None:
        if value is not None and not _HHMM.match(value):
            raise ValueError("Quiet hours must be 'HH:MM' (24-hour).")
        return value

    @model_validator(mode="after")
    def pair_together(self) -> "ReminderPreferencesIn":
        if (self.quiet_start is None) != (self.quiet_end is None):
            raise ValueError(
                "Quiet hours need both a start and an end (or neither)."
            )
        if self.quiet_start is not None and self.quiet_start == self.quiet_end:
            raise ValueError("Quiet-hours start and end must differ.")
        return self


class SnoozeIn(StrictModel):
    days: int = Field(ge=1, le=30)


class AcknowledgeIn(StrictModel):
    """Confirm a renewal. With a new expiry date the document's date
    is updated and a fresh reminder schedule is built from it; without
    one, the document's open reminders are simply acknowledged (the
    nagging stops, the rows stay as history)."""

    new_expiry_date: date | None = None

    @field_validator("new_expiry_date")
    @classmethod
    def sane_year(cls, value: date | None) -> date | None:
        if value is not None and not (MIN_YEAR <= value.year <= MAX_YEAR):
            raise ValueError(f"Year must be between {MIN_YEAR} and {MAX_YEAR}.")
        return value


class AcknowledgeOut(BaseModel):
    document_id: int
    expiry_date: date
    reminders_stopped: int
    rescheduled: bool


class FeedbackIn(StrictModel):
    """One pilot-feedback submission (Phase E step 2).

    Document numbers are refused by the service layer's date-aware
    detector (the agent's), not by a schema digit check: a plain
    digit-run validator would false-positive on dates like
    2027-03-01, which students legitimately mention, and a schema
    rejection would echo the refused number back in the error body.
    The service refusal never echoes it and never stores it.
    """

    category: str = Field(pattern=r"^(confused|bug|idea|other)$")
    message: str = Field(min_length=5, max_length=1000)

    @field_validator("message")
    @classmethod
    def _no_control_chars(cls, value: str) -> str:
        if _CONTROL_CHARS.search(value):
            raise ValueError("Control characters are not allowed.")
        return value

    @field_validator("message")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Tell us what happened in a few words.")
        return value


class FeedbackOut(BaseModel):
    id: int
    category: str
    message: str
    created_at: datetime | None


class DashboardOut(BaseModel):
    summary: dict[str, int]
    documents: list[DocumentOut]
