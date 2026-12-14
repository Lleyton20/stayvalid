"""Status engine: pure date math, no I/O, fully unit-testable.

All comparisons are date-to-date (never datetime), so a document is
"expired" starting the day *after* its expiry date regardless of the
user's timezone or the time of day the check runs.
"""

import calendar
from datetime import date
from enum import Enum


class DocumentStatus(str, Enum):
    valid = "valid"
    expiring_soon = "expiring_soon"  # <= 90 days
    urgent = "urgent"  # <= 30 days
    expired = "expired"


URGENT_DAYS = 30
EXPIRING_SOON_DAYS = 90


def days_remaining(expiry: date, today: date) -> int:
    return (expiry - today).days


def compute_status(expiry: date, today: date) -> DocumentStatus:
    remaining = days_remaining(expiry, today)
    if remaining < 0:
        return DocumentStatus.expired
    if remaining <= URGENT_DAYS:
        return DocumentStatus.urgent
    if remaining <= EXPIRING_SOON_DAYS:
        return DocumentStatus.expiring_soon
    return DocumentStatus.valid


def add_months(start: date, months: int) -> date:
    """Add calendar months, clamping the day (Jan 31 + 1mo -> Feb 28/29)."""
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def travel_signature_expiry(signed_on: date, on_opt: bool = False) -> date:
    """I-20 travel endorsements are generally valid 12 months
    (6 months while on post-completion OPT)."""
    return add_months(signed_on, 6 if on_opt else 12)
