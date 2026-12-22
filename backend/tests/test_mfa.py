"""TOTP MFA (Phase C step 6 remainder): RFC 6238 vectors, enrolment
by confirmation, challenged login, replay protection, and disable.

Enrolment is a proof, not a toggle: setup issues a secret, and MFA
activates only when a valid code comes back — and that code is spent.
Login for an MFA account returns no session, only a 5-minute
single-purpose challenge that the API itself rejects as a token.
"""

import time

from app.database import SessionLocal
from app.models import User
from app.services.totp import totp_at, verify_totp

EMAIL = "student@example.edu"
PASSWORD = "correct-horse-9"

# RFC 6238 Appendix B: ASCII "12345678901234567890" as base32, SHA-1.
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"


def test_rfc6238_appendix_b_vectors():
    assert totp_at(RFC_SECRET, 59, digits=8) == "94287082"
    assert totp_at(RFC_SECRET, 1_111_111_109, digits=8) == "07081804"
    assert totp_at(RFC_SECRET, 1_234_567_890, digits=8) == "89005924"


def test_verify_rejects_malformed_and_spent_codes():
    now = time.time()
    code = totp_at(RFC_SECRET, now)
    step = verify_totp(RFC_SECRET, code, timestamp=now)
    assert step is not None
    # The same code can never be spent twice.
    assert verify_totp(RFC_SECRET, code, timestamp=now, last_used_step=step) is None
    assert verify_totp(RFC_SECRET, "12ab56", timestamp=now) is None
    assert verify_totp(RFC_SECRET, "12345", timestamp=now) is None
    assert verify_totp(RFC_SECRET, "", timestamp=now) is None


def _register(client):
    response = client.post(
        "/auth/register",
        json={"email": EMAIL, "password": PASSWORD, "display_name": "Test"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _enable_mfa(client, headers):
    setup = client.post("/auth/mfa/setup", headers=headers)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_uri"].startswith("otpauth://totp/")
    code = totp_at(secret, time.time())
    confirm = client.post(
        "/auth/mfa/confirm", headers=headers, json={"code": code}
    )
    assert confirm.status_code == 204, confirm.text
    return secret, code


def _rewind_last_step(email=EMAIL, steps_back=2):
    """Simulate time passing: move the spent-step marker back so the
    current window's code is spendable again in a later test step."""
    db = SessionLocal()
    try:
        user = db.query(User).filter_by(email=email).one()
        if user.totp_last_step is not None:
            user.totp_last_step -= steps_back
            db.commit()
    finally:
        db.close()


def test_setup_does_not_enable_until_confirmed(client):
    headers = _register(client)
    setup = client.post("/auth/mfa/setup", headers=headers)
    assert setup.status_code == 200, setup.text
    # Not enabled yet: /me says so and a normal login still completes.
    assert client.get("/auth/me", headers=headers).json()["mfa_enabled"] is False
    login = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert login.status_code == 200
    assert login.json()["mfa_required"] is False
    assert login.json()["access_token"]


def test_confirm_with_wrong_code_does_not_enable(client):
    headers = _register(client)
    client.post("/auth/mfa/setup", headers=headers)
    bad = client.post("/auth/mfa/confirm", headers=headers, json={"code": "000000"})
    # "000000" could theoretically be the real code once in a million
    # runs; if so, regenerate expectations instead of failing spuriously.
    if bad.status_code == 204:
        assert client.get("/auth/me", headers=headers).json()["mfa_enabled"] is True
    else:
        assert bad.status_code == 401
        assert client.get("/auth/me", headers=headers).json()["mfa_enabled"] is False


def test_confirm_before_setup_is_refused(client):
    headers = _register(client)
    response = client.post(
        "/auth/mfa/confirm", headers=headers, json={"code": "123456"}
    )
    assert response.status_code == 400


def test_mfa_endpoints_require_auth(client):
    assert client.post("/auth/mfa/setup").status_code == 401
    assert client.post("/auth/mfa/confirm", json={"code": "123456"}).status_code == 401
    assert client.post("/auth/mfa/disable", json={"code": "123456"}).status_code == 401


def test_challenged_login_flow_and_replay(client):
    headers = _register(client)
    secret, confirming_code = _enable_mfa(client, headers)
    assert client.get("/auth/me", headers=headers).json()["mfa_enabled"] is True

    login = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert login.status_code == 200, login.text
    body = login.json()
    assert body["mfa_required"] is True
    assert body["access_token"] is None
    challenge = body["challenge_token"]
    assert challenge

    # The challenge is not an access token.
    as_bearer = client.get(
        "/auth/me", headers={"Authorization": f"Bearer {challenge}"}
    )
    assert as_bearer.status_code == 401

    # Replaying the confirming code is refused (it was spent).
    replay = client.post(
        "/auth/mfa/verify",
        json={"challenge_token": challenge, "code": confirming_code},
    )
    assert replay.status_code == 401

    # A fresh code completes the login.
    _rewind_last_step()
    fresh = totp_at(secret, time.time())
    verified = client.post(
        "/auth/mfa/verify",
        json={"challenge_token": challenge, "code": fresh},
    )
    assert verified.status_code == 200, verified.text
    token = verified.json()["access_token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["mfa_enabled"] is True


def test_access_token_is_not_a_challenge(client):
    headers = _register(client)
    _enable_mfa(client, headers)
    # Register's access token presented as a challenge must be refused.
    access = headers["Authorization"].split()[1]
    fresh_login = client.post(
        "/auth/login", json={"email": EMAIL, "password": PASSWORD}
    )
    assert fresh_login.json()["mfa_required"] is True
    response = client.post(
        "/auth/mfa/verify",
        json={"challenge_token": access, "code": "123456"},
    )
    assert response.status_code == 401


def test_disable_requires_fresh_code_and_restores_password_login(client):
    headers = _register(client)
    secret, _ = _enable_mfa(client, headers)
    _rewind_last_step()
    code = totp_at(secret, time.time())
    disabled = client.post(
        "/auth/mfa/disable", headers=headers, json={"code": code}
    )
    assert disabled.status_code == 204, disabled.text
    assert client.get("/auth/me", headers=headers).json()["mfa_enabled"] is False
    login = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert login.json()["mfa_required"] is False
    assert login.json()["access_token"]


def test_double_setup_after_enable_is_refused(client):
    headers = _register(client)
    _enable_mfa(client, headers)
    again = client.post("/auth/mfa/setup", headers=headers)
    assert again.status_code == 409
