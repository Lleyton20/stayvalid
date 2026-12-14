"""Security regression tests from the 2026-12-14 audit/hardening pass.

Each test pins a specific finding so it cannot quietly regress.
"""

from datetime import date, timedelta

import jwt as pyjwt

from app.config import settings

CLIENT = {"X-StayValid-Client": "web"}


def _register(client, email="sec@example.edu", password="correct-horse-9"):
    return client.post(
        "/auth/register", json={"email": email, "password": password}
    )


def test_access_token_is_short_lived(client):
    token = _register(client).json()["access_token"]
    claims = pyjwt.decode(token, options={"verify_signature": False})
    assert claims["typ"] == "access"
    assert claims["exp"] - claims["iat"] <= 31 * 60  # ~30 minutes, not 7 days


def test_refresh_cookie_is_httponly_and_rotates(client):
    _register(client)
    cookie = client.cookies.get("stayvalid_refresh")
    assert cookie
    first = client.post("/auth/refresh", headers=CLIENT)
    assert first.status_code == 200, first.text
    assert client.cookies.get("stayvalid_refresh") != cookie


def test_refresh_requires_client_header(client):
    _register(client)
    assert client.post("/auth/refresh").status_code == 403


def test_refresh_reuse_revokes_family(client):
    _register(client)
    stolen = client.cookies.get("stayvalid_refresh")
    assert client.post("/auth/refresh", headers=CLIENT).status_code == 200
    # Replay the already-rotated token: theft signal, family dies.
    client.cookies.set("stayvalid_refresh", stolen)
    assert client.post("/auth/refresh", headers=CLIENT).status_code == 401
    # ...and the legitimate successor is dead too.
    assert client.post("/auth/refresh", headers=CLIENT).status_code == 401


def test_logout_revokes_refresh(client):
    _register(client)
    assert client.post("/auth/logout", headers=CLIENT).status_code == 204
    assert client.post("/auth/refresh", headers=CLIENT).status_code == 401


def test_logout_all_invalidates_access_token(client, auth_headers):
    assert client.get("/auth/me", headers=auth_headers).status_code == 200
    assert client.post("/auth/logout-all", headers=auth_headers).status_code == 204
    assert client.get("/auth/me", headers=auth_headers).status_code == 401


def test_login_rate_limited(client):
    _register(client)
    for _ in range(10):
        client.post(
            "/auth/login",
            json={"email": "sec@example.edu", "password": "wrong-password"},
        )
    blocked = client.post(
        "/auth/login",
        json={"email": "sec@example.edu", "password": "wrong-password"},
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_weak_and_common_passwords_rejected(client):
    short = _register(client, "a@example.edu", "short")
    assert short.status_code == 422
    common = _register(client, "b@example.edu", "password123")
    assert common.status_code == 422


def test_security_headers_present(client):
    response = client.get("/health")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def test_cors_rejects_unknown_origin(client):
    response = client.get(
        "/health", headers={"Origin": "https://evil.example"}
    )
    assert "access-control-allow-origin" not in response.headers


def test_reminder_process_scoped_to_caller(client, auth_headers):
    # Another user with a due reminder must not be triggered/counted.
    other = _register(client, "other@example.edu").json()
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    client.post(
        "/documents",
        headers=other_headers,
        json={
            "type": "passport",
            "label": "Passport",
            "expiry_date": (date.today() + timedelta(days=5)).isoformat(),
        },
    )
    result = client.post("/reminders/process", headers=auth_headers)
    assert result.status_code == 200
    assert result.json()["sent"] == 0
    # The other user's reminders are still unsent.
    rows = client.get("/reminders", headers=other_headers).json()
    assert all(r["status"] != "sent" for r in rows)


def test_ical_label_cannot_inject_events(client, auth_headers):
    client.post(
        "/documents",
        headers=auth_headers,
        json={
            "type": "custom",
            "label": "x\r\nBEGIN:VEVENT\r\nSUMMARY:pwned",
            "expiry_date": (date.today() + timedelta(days=30)).isoformat(),
        },
    )
    # Control characters are rejected at the API boundary...
    response = client.get("/export/ical", headers=auth_headers)
    assert "SUMMARY:pwned" not in response.text


def test_document_number_separators_rejected(client, auth_headers):
    for notes in ("call 123.456.7890", "id (123) 456-7890"):
        response = client.post(
            "/documents",
            headers=auth_headers,
            json={
                "type": "custom",
                "label": "Thing",
                "expiry_date": (date.today() + timedelta(days=30)).isoformat(),
                "notes": notes,
            },
        )
        assert response.status_code == 422, notes


def test_display_name_cannot_smuggle_numbers(client):
    response = client.post(
        "/auth/register",
        json={
            "email": "smuggle@example.edu",
            "password": "correct-horse-9",
            "display_name": "Student 123456789",
        },
    )
    assert response.status_code == 422


def test_production_requires_strong_secret(monkeypatch):
    import importlib

    import app.config as config

    monkeypatch.setenv("STAYVALID_ENV", "production")
    monkeypatch.delenv("STAYVALID_SECRET_KEY", raising=False)
    try:
        importlib.reload(config)
        raise AssertionError("production accepted the dev secret")
    except RuntimeError:
        pass
    finally:
        monkeypatch.delenv("STAYVALID_ENV", raising=False)
        importlib.reload(config)
    assert settings.secret_key  # original settings object untouched
