"""EmailNotifier + outbox failure handling (Phase B step 1).

SMTP is faked at the factory seam — no network, no real credentials.
The worker tests prove a failed delivery is never marked sent and
never blocks other reminders in the same batch.
"""

import smtplib
from dataclasses import dataclass, field
from datetime import date, timedelta

import pytest

from app.services.notifier import ConsoleNotifier, EmailNotifier, get_notifier
from app.services.reminders import process_due_reminders

TODAY = date.today()


@pytest.fixture()
def db_session():
    from app.database import SessionLocal

    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


class FakeSMTP:
    """Records messages; can be told to fail the first N attempts."""

    instances: list["FakeSMTP"] = []
    failures_left: int = 0

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port
        self.started_tls = False
        self.login_args = None
        self.messages = []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        self.started_tls = True

    def login(self, username, password):
        self.login_args = (username, password)

    def send_message(self, message):
        if FakeSMTP.failures_left > 0:
            FakeSMTP.failures_left -= 1
            raise smtplib.SMTPException("temporary provider failure")
        self.messages.append(message)


@pytest.fixture(autouse=True)
def _reset_fake_smtp():
    FakeSMTP.instances = []
    FakeSMTP.failures_left = 0
    yield


def _notifier(**overrides):
    kwargs = dict(
        host="smtp.example.test",
        port=587,
        username="mailer",
        password="secret",
        from_email="reminders@stayvalid.app",
        smtp_factory=FakeSMTP,
        sleep=lambda _s: None,
    )
    kwargs.update(overrides)
    return EmailNotifier(**kwargs)


def test_email_notifier_sends_message_with_tls_and_login():
    _notifier().notify(
        to_email="student@example.edu", subject="StayValid: Passport",
        body="Your Passport expires in 30 day(s).",
    )
    assert len(FakeSMTP.instances) == 1
    server = FakeSMTP.instances[0]
    assert server.started_tls is True
    assert server.login_args == ("mailer", "secret")
    assert len(server.messages) == 1
    message = server.messages[0]
    assert message["To"] == "student@example.edu"
    assert message["From"] == "reminders@stayvalid.app"
    assert message["Subject"] == "StayValid: Passport"
    assert "expires in 30" in message.get_content()


def test_email_notifier_retries_then_succeeds():
    FakeSMTP.failures_left = 2
    sleeps = []
    _notifier(sleep=sleeps.append).notify(
        to_email="s@example.edu", subject="S", body="B"
    )
    assert len(FakeSMTP.instances) == 3  # 2 failures + 1 success
    assert sleeps == [0.5, 1.0]  # exponential backoff


def test_email_notifier_raises_after_retries_exhausted():
    FakeSMTP.failures_left = 99
    with pytest.raises(smtplib.SMTPException):
        _notifier(max_attempts=2).notify(
            to_email="s@example.edu", subject="S", body="B"
        )
    assert len(FakeSMTP.instances) == 2


def test_email_notifier_requires_host_and_from():
    with pytest.raises(ValueError):
        _notifier(host="")
    with pytest.raises(ValueError):
        _notifier(from_email="")


@dataclass
class FakeSettings:
    notifier: str = "console"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_starttls: bool = True
    email_max_attempts: int = 3


def test_get_notifier_defaults_to_console():
    assert isinstance(get_notifier(FakeSettings()), ConsoleNotifier)


def test_get_notifier_email_requires_smtp_config():
    with pytest.raises(RuntimeError):
        get_notifier(FakeSettings(notifier="email"))
    notifier = get_notifier(
        FakeSettings(
            notifier="email",
            smtp_host="smtp.example.test",
            smtp_from="reminders@stayvalid.app",
        )
    )
    assert isinstance(notifier, EmailNotifier)


def test_get_notifier_rejects_unknown_kind():
    with pytest.raises(RuntimeError):
        get_notifier(FakeSettings(notifier="pigeon"))


def _create(client, headers, label, days=10):
    response = client.post(
        "/documents",
        json={
            "type": "ead_card",
            "label": label,
            "expiry_date": (TODAY + timedelta(days=days)).isoformat(),
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text


class FlakyNotifier:
    """Fails for one label, succeeds for everything else."""

    def __init__(self, fail_label):
        self.fail_label = fail_label
        self.sent_subjects = []

    def notify(self, *, to_email, subject, body):
        if self.fail_label in subject:
            raise RuntimeError("provider down")
        self.sent_subjects.append(subject)


def test_worker_failed_delivery_stays_due_and_batch_continues(
    client, auth_headers, db_session
):
    _create(client, auth_headers, "Failing Card")
    _create(client, auth_headers, "Working Card")
    notifier = FlakyNotifier("Failing Card")
    sent = process_due_reminders(db_session, TODAY, notifier=notifier)
    # Each document has 4 due reminders (90/60/30/14 for +10 days).
    assert sent == 4
    assert len(notifier.sent_subjects) == 4
    reminders = client.get("/reminders", headers=auth_headers).json()
    assert sum(1 for r in reminders if r["status"] == "sent") == 4
    assert sum(1 for r in reminders if r["status"] == "due") == 4

    # Next run with a healthy notifier delivers the leftovers once.
    healthy = FlakyNotifier("nothing matches this")
    assert process_due_reminders(db_session, TODAY, notifier=healthy) == 4
    assert process_due_reminders(db_session, TODAY, notifier=healthy) == 0
