"""Reminder scheduler (Phase B step 2).

The scheduler is tested at three levels: the pure per-user local-date
math, one tick over real outbox rows (timezone-aware due-ness and
restart idempotency), and the loop itself (fresh session per tick, a
failed tick does not stop the next one).
"""

from datetime import date, datetime, timezone

import pytest

from app.database import SessionLocal
from app.models import Document, Reminder, User
from app.services.scheduler import local_today, run_once, run_scheduler

# 2027-01-15 04:00 UTC is still Jan 14 in Chicago (UTC-6) and already
# the afternoon of Jan 15 in Auckland (UTC+13).
NOW = datetime(2027, 1, 15, 4, 0, tzinfo=timezone.utc)


@pytest.fixture()
def db_session(client):
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


class RecordingNotifier:
    def __init__(self):
        self.sent_subjects = []

    def notify(self, *, to_email, subject, body):
        self.sent_subjects.append(subject)


def test_local_today_uses_each_users_timezone():
    assert local_today(NOW, "UTC") == date(2027, 1, 15)
    assert local_today(NOW, "America/Chicago") == date(2027, 1, 14)
    assert local_today(NOW, "Pacific/Auckland") == date(2027, 1, 15)
    # Late-evening UTC flips Auckland to the next day first.
    late = datetime(2027, 1, 15, 12, 0, tzinfo=timezone.utc)
    assert local_today(late, "Pacific/Auckland") == date(2027, 1, 16)
    assert local_today(late, "America/Chicago") == date(2027, 1, 15)


def test_local_today_falls_back_to_utc_for_unknown_zone():
    assert local_today(NOW, "Mars/Olympus") == date(2027, 1, 15)
    assert local_today(NOW, None) == date(2027, 1, 15)
    assert local_today(NOW, "") == date(2027, 1, 15)


def _seed_user_with_due_reminder(db, email, tz_name, remind_on):
    user = User(
        email=email,
        display_name="Scheduler Test",
        hashed_password="not-a-real-hash",
        timezone=tz_name,
    )
    db.add(user)
    db.flush()
    doc = Document(
        user_id=user.id,
        type="passport",
        label="Passport",
        expiry_date=date(2027, 4, 15),
    )
    db.add(doc)
    db.flush()
    reminder = Reminder(
        user_id=user.id,
        document_id=doc.id,
        offset_days=90,
        remind_on=remind_on,
        status="pending",
    )
    db.add(reminder)
    db.commit()
    return user, reminder


def test_run_once_sends_only_when_due_in_users_own_timezone(db_session):
    # Both reminders are dated Jan 15. At 04:00 UTC that date has
    # arrived in Auckland but not yet in Chicago.
    _seed_user_with_due_reminder(
        db_session, "chicago@example.edu", "America/Chicago", date(2027, 1, 15)
    )
    _seed_user_with_due_reminder(
        db_session, "auckland@example.edu", "Pacific/Auckland", date(2027, 1, 15)
    )
    notifier = RecordingNotifier()
    result = run_once(db_session, notifier=notifier, now_utc=NOW)
    assert result == {"sent": 1, "users": 2}
    assert len(notifier.sent_subjects) == 1

    # Six hours later Chicago reaches Jan 15 and gets its reminder.
    later = datetime(2027, 1, 15, 10, 0, tzinfo=timezone.utc)
    result = run_once(db_session, notifier=notifier, now_utc=later)
    assert result["sent"] == 1
    assert len(notifier.sent_subjects) == 2


def test_run_once_is_idempotent_across_restart(db_session):
    _seed_user_with_due_reminder(
        db_session, "utc@example.edu", "UTC", date(2027, 1, 15)
    )
    notifier = RecordingNotifier()
    assert run_once(db_session, notifier=notifier, now_utc=NOW)["sent"] == 1

    # Simulate a worker restart: a brand-new session over the same
    # database must send nothing — sent rows are never re-sent.
    fresh = SessionLocal()
    try:
        assert run_once(fresh, notifier=notifier, now_utc=NOW)["sent"] == 0
    finally:
        fresh.close()
    assert len(notifier.sent_subjects) == 1


def test_run_scheduler_loops_with_fresh_sessions_and_survives_a_bad_tick(
    db_session,
):
    _seed_user_with_due_reminder(
        db_session, "loop@example.edu", "UTC", date(2027, 1, 15)
    )
    sessions_made = []

    def factory():
        session = SessionLocal()
        sessions_made.append(session)
        return session

    calls = {"n": 0}

    def flaky_now():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("clock exploded")
        return NOW

    notifier = RecordingNotifier()
    total = run_scheduler(
        factory,
        interval_seconds=1,
        notifier=notifier,
        max_ticks=3,
        sleep=lambda _s: None,
        now_fn=flaky_now,
    )
    # Tick 1 failed, tick 2 sent the reminder, tick 3 sent nothing.
    assert total == 1
    assert len(notifier.sent_subjects) == 1
    assert len(sessions_made) == 3  # one fresh session per tick


def test_run_scheduler_rejects_zero_interval():
    with pytest.raises(ValueError):
        run_scheduler(SessionLocal, interval_seconds=0, max_ticks=1)


def test_timezone_setting_validates_and_persists(client, auth_headers):
    assert client.get("/auth/me", headers=auth_headers).json()["timezone"] == "UTC"

    updated = client.put(
        "/settings/timezone",
        json={"timezone": "America/Chicago"},
        headers=auth_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["timezone"] == "America/Chicago"
    assert (
        client.get("/auth/me", headers=auth_headers).json()["timezone"]
        == "America/Chicago"
    )

    bad = client.put(
        "/settings/timezone",
        json={"timezone": "Mars/Olympus"},
        headers=auth_headers,
    )
    assert bad.status_code == 422
