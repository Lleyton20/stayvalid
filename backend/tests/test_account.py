"""Account export + deletion (Phase C step 5)."""

import json

from app.database import SessionLocal
from app.models import Document, RefreshToken, Reminder, User
from sqlalchemy import func, select


def _add_document(client, headers):
    resp = client.post(
        "/documents",
        headers=headers,
        json={
            "type": "passport",
            "label": "Passport",
            "expiry_date": "2028-06-01",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_export_requires_auth(client):
    assert client.get("/account/export").status_code == 401


def test_export_contains_only_own_data_without_credentials(client, auth_headers):
    _add_document(client, auth_headers)
    # A second student whose data must not leak into the export.
    other = client.post(
        "/auth/register",
        json={
            "email": "other@example.edu",
            "password": "correct-horse-9",
            "display_name": "Other",
        },
    )
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    client.post(
        "/documents",
        headers=other_headers,
        json={"type": "ead_card", "label": "Other EAD", "expiry_date": "2027-01-01"},
    )

    resp = client.get("/account/export", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"
    assert "attachment" in resp.headers["content-disposition"]
    data = json.loads(resp.content)
    assert data["format"] == "stayvalid-account-export-v1"
    assert data["account"]["email"] == "student@example.edu"
    assert [d["label"] for d in data["documents"]] == ["Passport"]
    assert data["reminders"], "creating a document should schedule reminders"
    assert all(r["document_id"] == data["documents"][0]["id"] for r in data["reminders"])
    raw = resp.content.decode()
    assert "hashed_password" not in raw
    assert "token_hash" not in raw
    assert "$argon2" not in raw


def test_delete_requires_correct_password(client, auth_headers):
    resp = client.request(
        "DELETE", "/account", headers=auth_headers, json={"password": "wrong-password"}
    )
    assert resp.status_code == 401
    # Account still works after a failed attempt.
    assert client.get("/auth/me", headers=auth_headers).status_code == 200


def test_delete_removes_everything_and_blocks_login(client, auth_headers):
    _add_document(client, auth_headers)
    resp = client.request(
        "DELETE", "/account", headers=auth_headers, json={"password": "correct-horse-9"}
    )
    assert resp.status_code == 204, resp.text
    assert client.get("/auth/me", headers=auth_headers).status_code == 401
    login = client.post(
        "/auth/login",
        json={"email": "student@example.edu", "password": "correct-horse-9"},
    )
    assert login.status_code == 401
    with SessionLocal() as db:
        for model in (User, Document, Reminder, RefreshToken):
            assert db.scalar(select(func.count()).select_from(model)) == 0, model


def test_delete_leaves_other_users_untouched(client, auth_headers):
    other = client.post(
        "/auth/register",
        json={
            "email": "other@example.edu",
            "password": "correct-horse-9",
            "display_name": "Other",
        },
    )
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    resp = client.request(
        "DELETE", "/account", headers=auth_headers, json={"password": "correct-horse-9"}
    )
    assert resp.status_code == 204
    assert client.get("/auth/me", headers=other_headers).status_code == 200
