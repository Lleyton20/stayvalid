from datetime import date, timedelta

from app.services.status import (
    DocumentStatus,
    add_months,
    compute_status,
    days_remaining,
    travel_signature_expiry,
)

TODAY = date(2026, 12, 14)


def test_status_boundaries():
    assert compute_status(TODAY - timedelta(days=1), TODAY) is DocumentStatus.expired
    assert compute_status(TODAY, TODAY) is DocumentStatus.urgent  # expires today
    assert compute_status(TODAY + timedelta(days=30), TODAY) is DocumentStatus.urgent
    assert compute_status(TODAY + timedelta(days=31), TODAY) is DocumentStatus.expiring_soon
    assert compute_status(TODAY + timedelta(days=90), TODAY) is DocumentStatus.expiring_soon
    assert compute_status(TODAY + timedelta(days=91), TODAY) is DocumentStatus.valid


def test_days_remaining_across_leap_day():
    # 2028 is a leap year: Feb 28 -> Mar 1 spans Feb 29.
    assert days_remaining(date(2028, 3, 1), date(2028, 2, 28)) == 2
    assert days_remaining(date(2027, 3, 1), date(2027, 2, 28)) == 1


def test_year_boundary():
    assert days_remaining(date(2027, 1, 1), date(2026, 12, 31)) == 1
    assert compute_status(date(2027, 1, 15), date(2026, 12, 31)) is DocumentStatus.urgent


def test_add_months_clamps_day():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)  # leap year
    assert add_months(date(2026, 12, 14), 12) == date(2027, 12, 14)


def test_travel_signature_windows():
    signed = date(2026, 9, 1)
    assert travel_signature_expiry(signed) == date(2027, 9, 1)
    assert travel_signature_expiry(signed, on_opt=True) == date(2027, 3, 1)
