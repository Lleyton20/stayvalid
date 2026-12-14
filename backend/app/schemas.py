"""API schemas.

Every input model forbids unknown fields: a client literally cannot
send `passport_number` or `sevis_id` — the API rejects it with 422.
Free-text fields reject long digit runs so document numbers can't be
smuggled into notes either.
"""

import re
from datetime import date

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .models import DocumentType
from .services.reminders import ALLOWED_OFFSETS

_LONG_DIGITS = re.compile(r"\d{7,}")
MIN_YEAR, MAX_YEAR = 2000, 2100


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _reject_document_numbers(value: str | None) -> str | None:
    if value and _LONG_DIGITS.search(value.replace(" ", "").replace("-", "")):
        raise ValueError(
            "Do not enter document numbers. StayValid stores dates, "
            "not documents."
        )
    return value


class RegisterIn(StrictModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(default="", max_length=120)


class LoginIn(StrictModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: int
    email: str
    display_name: str
    reminder_offsets: list[int]


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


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


class DashboardOut(BaseModel):
    summary: dict[str, int]
    documents: list[DocumentOut]
