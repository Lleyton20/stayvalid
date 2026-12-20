"""Password reset (Phase C step 6).

The flow's contract: requesting a link never reveals whether the
email has an account; the database stores only a hash of the token;
a token is single-use, expiring, and superseded by a newer request;
and a successful reset changes the password and revokes every session.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

import app.routers.auth as auth_router
from app.database import SessionLocal
from app.models import PasswordResetToken, User
from app.services.password_reset import (
    ConsoleResetMailer,
    SmtpResetMailer,
    build_reset_link,
    get_reset_mailer,
)

REGISTER = {
    "email": "student@example.edu",
    "password": "correct-horse-9",
    "display_name": "Test Student",
}
NEW_PASSWORD = "brand-new-password-7"


class CapturingMailer:
    """Stands in for email delivery; records (email, link) pairs."""

    def __init__(self):
        self.sent = []

    def send_reset(self, *, to_email, reset_link):
        self.sent.append((to_email, reset_link))


def _register(client):
    resp = client.post("/auth/register", json=REGISTER)
    assert resp.status_code == 201, resp.text
    return resp


def _request(client, mailer, email=REGISTER["email"]):
    """Drive the request endpoint with the capturing mailer installed."""
    original = auth_router.get_reset_mailer
    auth_router.get_reset_mailer = lambda: mailer
    try:
        return client.post(
            "/auth/password-reset/request", json={"email": email}
        )
    finally:
        auth_router.get_reset_mailer = original


def _token_from_link(link):
    assert "#reset=" in link
    return link.split("#reset=", 1)[1]


def _confirm(client, token, new_password=NEW_PASSWORD):
    return client.post(
        "/auth/password-reset/confirm",
        json={"token": token, "new_password": new_password},
    )


def _login(client, password):
    return client.post(
        "/auth/login",
        json={"email": REGISTER["email"], "password": password},
    )


def test_request_for_unknown_email_looks_identical_and_creates_nothing(client):
    mailer = CapturingMailer()
    resp = _request(client, mailer, email="ghost@example.edu")
    assert resp.status_code == 202
    assert "If an account exists" in resp.json()["detail"]
    assert mailer.sent == []
    db = SessionLocal()
    try:
        assert db.scalars(select(PasswordResetToken)).all() == []
    finally:
        db.close()


def test_request_response_same_for_known_and_unknown_email(client):
    _register(client)
    known = _request(client, CapturingMailer())
    unknown = _request(client, CapturingMailer(), email="ghost@example.edu")
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()


def test_token_is_stored_hashed_only(client):
    _register(client)
    mailer = CapturingMailer()
    assert _request(client, mailer).status_code == 202
    assert len(mailer.sent) == 1
    to_email, link = mailer.sent[0]
    assert to_email == REGISTER["email"]
    raw = _token_from_link(link)
    db = SessionLocal()
    try:
        rows = db.scalars(select(PasswordResetToken)).all()
        assert len(rows) == 1
        assert rows[0].token_hash != raw
        assert len(rows[0].token_hash) == 64  # SHA-256 hex
        assert raw not in rows[0].token_hash
        assert rows[0].used_at is None
    finally:
        db.close()


def test_confirm_changes_password_and_spends_token(client):
    _register(client)
    mailer = CapturingMailer()
    _request(client, mailer)
    token = _token_from_link(mailer.sent[0][1])

    resp = _confirm(client, token)
    assert resp.status_code == 204, resp.text
    assert _login(client, REGISTER["password"]).status_code == 401
    assert _login(client, NEW_PASSWORD).status_code == 200

    # Single-use: the same link can never be spent twice.
    assert _confirm(client, token).status_code == 400
    assert _login(client, NEW_PASSWORD).status_code == 200


def test_unknown_token_is_a_generic_400_and_changes_nothing(client):
    _register(client)
    resp = _confirm(client, "x" * 43)
    assert resp.status_code == 400
    assert "invalid or has expired" in resp.json()["detail"]
    assert _login(client, REGISTER["password"]).status_code == 200


def test_expired_token_is_refused(client):
    _register(client)
    mailer = CapturingMailer()
    _request(client, mailer)
    token = _token_from_link(mailer.sent[0][1])
    db = SessionLocal()
    try:
        row = db.scalar(select(PasswordResetToken))
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()
    assert _confirm(client, token).status_code == 400
    assert _login(client, REGISTER["password"]).status_code == 200


def test_new_request_supersedes_the_previous_link(client):
    _register(client)
    mailer = CapturingMailer()
    _request(client, mailer)
    first = _token_from_link(mailer.sent[0][1])
    _request(client, mailer)
    second = _token_from_link(mailer.sent[1][1])
    assert first != second
    assert _confirm(client, first).status_code == 400
    assert _confirm(client, second).status_code == 204


def test_reset_revokes_existing_sessions(client):
    registered = _register(client)
    old_access = registered.json()["access_token"]
    assert client.get(
        "/auth/me", headers={"Authorization": f"Bearer {old_access}"}
    ).status_code == 200

    mailer = CapturingMailer()
    _request(client, mailer)
    token = _token_from_link(mailer.sent[0][1])
    assert _confirm(client, token).status_code == 204

    # The pre-reset access token dies with the token-version bump…
    assert client.get(
        "/auth/me", headers={"Authorization": f"Bearer {old_access}"}
    ).status_code == 401
    # …and the pre-reset refresh cookie can no longer rotate.
    refreshed = client.post(
        "/auth/refresh", headers={"X-StayValid-Client": "web"}
    )
    assert refreshed.status_code == 401


def test_new_password_follows_registration_rules(client):
    _register(client)
    mailer = CapturingMailer()
    _request(client, mailer)
    token = _token_from_link(mailer.sent[0][1])
    # Too short, and a denylisted common password: both refused by
    # schema validation before the token is ever looked up.
    assert _confirm(client, token, "short").status_code == 422
    assert _confirm(client, token, "password123").status_code == 422
    # The token survives the refused attempts and still works.
    assert _confirm(client, token).status_code == 204


def test_reset_link_uses_fragment_and_configured_base():
    link = build_reset_link("https://stayvalid.example.edu/", "tok123")
    assert link == "https://stayvalid.example.edu/#reset=tok123"


def test_console_mailer_refuses_in_production():
    mailer = ConsoleResetMailer(is_production=True)
    try:
        mailer.send_reset(
            to_email="a@example.edu", reset_link="https://x/#reset=t"
        )
    except RuntimeError as exc:
        assert "not configured" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("production console mailer must refuse")


def test_mailer_factory_fails_fast_for_email_without_smtp():
    class FakeSettings:
        notifier = "email"
        smtp_host = ""
        smtp_from = ""
        is_production = False

    try:
        get_reset_mailer(FakeSettings())
    except RuntimeError as exc:
        assert "STAYVALID_SMTP_HOST" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("email mailer without SMTP must fail fast")


def test_mailer_factory_builds_smtp_mailer_from_settings():
    class FakeSettings:
        notifier = "email"
        smtp_host = "smtp.example.edu"
        smtp_port = 587
        smtp_username = "stayvalid"
        smtp_password = "unused-in-test"
        smtp_from = "noreply@example.edu"
        smtp_use_starttls = True
        email_max_attempts = 3
        is_production = False

    assert isinstance(get_reset_mailer(FakeSettings()), SmtpResetMailer)
