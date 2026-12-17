"""Reminder preferences (Phase B step 4): channel choice, quiet
hours, snooze, and acknowledge ("I renewed it").

The promise being tested: preferences *respect* the student. An
in-app-only student is never emailed; a student in quiet hours is
not emailed until the window ends; snoozing moves exactly one nudge;
acknowledging stops the nagging for a document — with a new expiry
date it also rebuilds the schedule from that date.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from app.database import SessionLocal
from app.models import Document, Reminder, User
from app.services.queue import InMemoryReminderQueue, drain_queue, enqueue_due
from app.services.reminders import process_due_reminders
from app.services.scheduler import in_quiet_hours, run_once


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


def _seed_user(db, email, *, channel="email", quiet_start=None, quiet_end=None,
               tz_name="UTC", remind_on=date(2027, 1, 15)):
    user = User(
        email=email,
        display_name="Preferences Test",
        hashed_password="not-a-real-hash",
        timezone=tz_name,
        reminder_channel=channel,
        quiet_start=quiet_start,
        quiet_end=quiet_end,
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
    return user, doc, reminder


# ---------- quiet-hours predicate ----------


def _at(hour, minute=0):
    return datetime(2027, 1, 15, hour, minute, tzinfo=timezone.utc)


def test_quiet_hours_same_day_window():
    assert in_quiet_hours(_at(13), "12:00", "14:00")
    assert in_quiet_hours(_at(12), "12:00", "14:00")  # start inclusive
    assert not in_quiet_hours(_at(14), "12:00", "14:00")  # end exclusive
    assert not in_quiet_hours(_at(9), "12:00", "14:00")


def test_quiet_hours_overnight_window_wraps_midnight():
    assert in_quiet_hours(_at(23, 30), "22:00", "07:00")
    assert in_quiet_hours(_at(3), "22:00", "07:00")
    assert not in_quiet_hours(_at(7), "22:00", "07:00")
    assert not in_quiet_hours(_at(21, 59), "22:00", "07:00")


def test_quiet_hours_disabled_without_a_pair():
    assert not in_quiet_hours(_at(3), None, None)
    assert not in_quiet_hours(_at(3), "22:00", None)
    assert not in_quiet_hours(_at(3), "07:00", "07:00")


# ---------- channel choice ----------


def test_in_app_channel_is_never_emailed(db_session):
    user, _doc, reminder = _seed_user(
        db_session, "inapp@example.edu", channel="in_app"
    )
    notifier = RecordingNotifier()
    sent = process_due_reminders(db_session, date(2027, 1, 15), notifier=notifier)
    assert sent == 0
    assert notifier.sent_subjects == []
    db_session.refresh(reminder)
    # Still due — visible in the dashboard, not silently swallowed.
    assert reminder.status == "due"


def test_in_app_channel_is_never_queued(db_session):
    _seed_user(db_session, "inappq@example.edu", channel="in_app")
    queue = InMemoryReminderQueue()
    assert enqueue_due(db_session, queue, date(2027, 1, 15)) == 0
    assert queue.depth() == 0


def test_queue_drain_skips_a_user_who_switched_to_in_app(db_session):
    user, _doc, reminder = _seed_user(db_session, "switch@example.edu")
    queue = InMemoryReminderQueue()
    assert enqueue_due(db_session, queue, date(2027, 1, 15)) == 1
    user.reminder_channel = "in_app"
    db_session.commit()
    notifier = RecordingNotifier()
    sent = drain_queue(
        db_session, queue, notifier, today_for=lambda owner: date(2027, 1, 15)
    )
    assert sent == 0
    assert notifier.sent_subjects == []
    assert queue.depth() == 0  # claim acked, not stuck in processing
    db_session.refresh(reminder)
    assert reminder.status == "due"


# ---------- quiet hours in the scheduler ----------


def test_scheduler_defers_email_during_quiet_hours(db_session):
    # 03:00 UTC, quiet 22:00–07:00 in the student's own (UTC) zone.
    _seed_user(
        db_session,
        "quiet@example.edu",
        quiet_start="22:00",
        quiet_end="07:00",
    )
    notifier = RecordingNotifier()
    during = datetime(2027, 1, 15, 3, 0, tzinfo=timezone.utc)
    assert run_once(db_session, notifier=notifier, now_utc=during)["sent"] == 0
    assert notifier.sent_subjects == []

    # First tick after the window ends: the reminder goes out.
    after = datetime(2027, 1, 15, 8, 0, tzinfo=timezone.utc)
    assert run_once(db_session, notifier=notifier, now_utc=after)["sent"] == 1
    assert len(notifier.sent_subjects) == 1


def test_quiet_hours_use_the_students_own_timezone(db_session):
    # Same instant: 03:00 UTC is 21:00 the previous evening in
    # Chicago (UTC-6) — outside a 22:00–07:00 window there, so the
    # Chicago student is emailed while a UTC student is not.
    _seed_user(
        db_session,
        "quiet-utc@example.edu",
        quiet_start="22:00",
        quiet_end="07:00",
    )
    _seed_user(
        db_session,
        "awake-chicago@example.edu",
        quiet_start="22:00",
        quiet_end="07:00",
        tz_name="America/Chicago",
        # Jan 14 in Chicago at this instant, so a Jan-14 reminder is
        # locally due — and 21:00 local is outside the quiet window.
        remind_on=date(2027, 1, 14),
    )
    notifier = RecordingNotifier()
    now = datetime(2027, 1, 15, 3, 0, tzinfo=timezone.utc)
    result = run_once(db_session, notifier=notifier, now_utc=now)
    assert result["sent"] == 1
    assert len(notifier.sent_subjects) == 1


# ---------- preferences API ----------


def _make_document(client, auth_headers, expiry="2027-06-01"):
    response = client.post(
        "/documents",
        json={"type": "passport", "label": "Passport", "expiry_date": expiry},
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_preferences_defaults_and_update(client, auth_headers):
    me = client.get("/auth/me", headers=auth_headers).json()
    assert me["reminder_channel"] == "email"
    assert me["quiet_start"] is None and me["quiet_end"] is None

    updated = client.put(
        "/settings/preferences",
        json={"channel": "in_app", "quiet_start": "22:00", "quiet_end": "07:00"},
        headers=auth_headers,
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["reminder_channel"] == "in_app"
    assert body["quiet_start"] == "22:00" and body["quiet_end"] == "07:00"
    assert client.get("/auth/me", headers=auth_headers).json()["reminder_channel"] == "in_app"


def test_preferences_validation(client, auth_headers):
    bad_channel = client.put(
        "/settings/preferences",
        json={"channel": "sms"},
        headers=auth_headers,
    )
    assert bad_channel.status_code == 422

    half_pair = client.put(
        "/settings/preferences",
        json={"channel": "email", "quiet_start": "22:00"},
        headers=auth_headers,
    )
    assert half_pair.status_code == 422

    equal_pair = client.put(
        "/settings/preferences",
        json={"channel": "email", "quiet_start": "07:00", "quiet_end": "07:00"},
        headers=auth_headers,
    )
    assert equal_pair.status_code == 422

    bad_format = client.put(
        "/settings/preferences",
        json={"channel": "email", "quiet_start": "10pm", "quiet_end": "07:00"},
        headers=auth_headers,
    )
    assert bad_format.status_code == 422


# ---------- snooze ----------


def _first_reminder(client, auth_headers):
    rows = client.get("/reminders", headers=auth_headers).json()
    assert rows, "expected the seeded document to have reminders"
    return rows[0]


def test_snooze_moves_one_reminder_from_today(client, auth_headers):
    _make_document(client, auth_headers)
    first = _first_reminder(client, auth_headers)
    response = client.post(
        f"/reminders/{first['id']}/snooze",
        json={"days": 7},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    expected = date.today() + timedelta(days=7)
    assert body["remind_on"] == expected.isoformat()
    assert body["status"] == "pending"


def test_snooze_rejects_history_and_strangers(client, auth_headers):
    _make_document(client, auth_headers)
    first = _first_reminder(client, auth_headers)

    ack = client.post(
        f"/reminders/{first['id']}/acknowledge",
        json={},
        headers=auth_headers,
    )
    assert ack.status_code == 200, ack.text
    snoozed = client.post(
        f"/reminders/{first['id']}/snooze",
        json={"days": 3},
        headers=auth_headers,
    )
    assert snoozed.status_code == 400

    missing = client.post(
        "/reminders/999999/snooze", json={"days": 3}, headers=auth_headers
    )
    assert missing.status_code == 404

    out_of_range = client.post(
        f"/reminders/{first['id']}/snooze",
        json={"days": 31},
        headers=auth_headers,
    )
    assert out_of_range.status_code == 422


# ---------- acknowledge ----------


def test_acknowledge_without_date_stops_the_nagging(client, auth_headers):
    doc = _make_document(client, auth_headers)
    first = _first_reminder(client, auth_headers)
    response = client.post(
        f"/reminders/{first['id']}/acknowledge",
        json={},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["document_id"] == doc["id"]
    assert body["rescheduled"] is False
    assert body["reminders_stopped"] >= 1

    rows = client.get("/reminders", headers=auth_headers).json()
    mine = [r for r in rows if r["document_id"] == doc["id"]]
    assert mine and all(r["status"] == "acknowledged" for r in mine)


def test_acknowledge_with_new_expiry_reschedules(client, auth_headers):
    doc = _make_document(client, auth_headers, expiry="2027-06-01")
    first = _first_reminder(client, auth_headers)
    new_expiry = date.today() + timedelta(days=400)
    response = client.post(
        f"/reminders/{first['id']}/acknowledge",
        json={"new_expiry_date": new_expiry.isoformat()},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["rescheduled"] is True
    assert body["expiry_date"] == new_expiry.isoformat()
    assert body["reminders_stopped"] >= 1

    documents = client.get("/documents", headers=auth_headers).json()
    mine = [d for d in documents if d["id"] == doc["id"]]
    assert mine[0]["expiry_date"] == new_expiry.isoformat()

    rows = client.get("/reminders", headers=auth_headers).json()
    mine_rows = [r for r in rows if r["document_id"] == doc["id"]]
    assert mine_rows and all(
        r["status"] in ("pending", "due") for r in mine_rows
    )
    # The fresh schedule is anchored to the new expiry, not the old.
    assert all(
        date.fromisoformat(r["remind_on"]) < new_expiry for r in mine_rows
    )


def test_acknowledge_rejects_a_past_new_expiry(client, auth_headers):
    _make_document(client, auth_headers)
    first = _first_reminder(client, auth_headers)
    past = date.today() - timedelta(days=1)
    response = client.post(
        f"/reminders/{first['id']}/acknowledge",
        json={"new_expiry_date": past.isoformat()},
        headers=auth_headers,
    )
    assert response.status_code == 400
