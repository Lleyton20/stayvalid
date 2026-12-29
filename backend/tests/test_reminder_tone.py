"""Reminder escalation tone (Phase B step 4 remainder).

The promise being tested: a reminder's firmness matches the
dashboard's own status for the same date — calm early, direct in
the final week, and a clear DSO prompt once a date has passed —
because tone is chosen by the same deterministic thresholds the
status engine uses, never by guesswork at send time.
"""

from datetime import date, timedelta

import pytest

from app.database import SessionLocal
from app.models import Document, Reminder, User
from app.services.reminders import process_due_reminders, reminder_tone


@pytest.fixture()
def db_session(client):
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.mark.parametrize(
    "days,level,prefix",
    [
        (180, "early", "Heads up"),
        (91, "early", "Heads up"),
        (90, "approaching", "Coming up"),
        (31, "approaching", "Coming up"),
        (30, "urgent", "Urgent"),
        (8, "urgent", "Urgent"),
        (7, "final_week", "Final week"),
        (0, "final_week", "Final week"),
        (-1, "expired", "Expired"),
        (-30, "expired", "Expired"),
    ],
)
def test_tone_levels_follow_status_thresholds(days, level, prefix):
    tone = reminder_tone(days)
    assert tone.level == level
    assert tone.subject_prefix == prefix
    assert tone.action  # every level carries a next step


def test_expired_tone_points_at_the_dso():
    assert "DSO" in reminder_tone(-1).action


def test_early_tone_stays_calm():
    assert "No rush" in reminder_tone(120).action


class RecordingNotifier:
    def __init__(self):
        self.sent = []

    def notify(self, *, to_email, subject, body):
        self.sent.append((subject, body))


def _seed_due(db, email, *, today, days_left):
    user = User(
        email=email,
        display_name="Tone Test",
        hashed_password="not-a-real-hash",
        reminder_channel="email",
    )
    db.add(user)
    db.flush()
    doc = Document(
        user_id=user.id,
        type="passport",
        label="Passport",
        expiry_date=today + timedelta(days=days_left),
    )
    db.add(doc)
    db.flush()
    reminder = Reminder(
        user_id=user.id,
        document_id=doc.id,
        offset_days=max(days_left, 0),
        remind_on=today,
        status="due",
    )
    db.add(reminder)
    db.commit()
    return reminder


def test_delivered_reminder_escalates_with_days_left(db_session):
    today = date(2027, 1, 15)
    _seed_due(db_session, "urgent@example.edu", today=today, days_left=12)
    _seed_due(db_session, "early@example.edu", today=today, days_left=120)
    notifier = RecordingNotifier()
    sent = process_due_reminders(db_session, today, notifier=notifier)
    assert sent == 2
    subjects = sorted(subject for subject, _body in notifier.sent)
    assert any(s.startswith("StayValid: Urgent: Passport") for s in subjects)
    assert any(s.startswith("StayValid: Heads up: Passport") for s in subjects)
    for _subject, body in notifier.sent:
        assert "confirm next steps with your DSO" in body


def test_delivered_reminder_for_an_expired_date_says_so(db_session):
    today = date(2027, 1, 15)
    _seed_due(db_session, "expired@example.edu", today=today, days_left=-3)
    notifier = RecordingNotifier()
    assert process_due_reminders(db_session, today, notifier=notifier) == 1
    subject, body = notifier.sent[0]
    assert subject.startswith("StayValid: Expired: Passport expired on")
    assert "Contact your DSO promptly" in body
