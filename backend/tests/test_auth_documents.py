from datetime import date, timedelta

TODAY = date.today()


def _doc(**overrides):
    payload = {
        "type": "passport",
        "label": "Passport",
        "expiry_date": (TODAY + timedelta(days=200)).isoformat(),
        "issue_date": (TODAY - timedelta(days=300)).isoformat(),
    }
    payload.update(overrides)
    return payload


def test_register_login_me(client):
    created = client.post(
        "/auth/register",
        json={"email": "a@b.edu", "password": "password-123", "display_name": "A"},
    )
    assert created.status_code == 201
    duplicate = client.post(
        "/auth/register", json={"email": "a@b.edu", "password": "password-123"}
    )
    assert duplicate.status_code == 409
    wrong = client.post(
        "/auth/login", json={"email": "a@b.edu", "password": "nope-nope"}
    )
    assert wrong.status_code == 401
    login = client.post(
        "/auth/login", json={"email": "a@b.edu", "password": "password-123"}
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    me = client.get("/auth/me", headers=headers)
    assert me.json()["email"] == "a@b.edu"
    assert me.json()["reminder_offsets"] == [90, 60, 30, 14, 7, 1]


def test_unauthenticated_rejected(client):
    assert client.get("/dashboard").status_code == 401
    assert client.get(
        "/dashboard", headers={"Authorization": "Bearer garbage"}
    ).status_code == 401


def test_document_crud_and_dashboard(client, auth_headers):
    created = client.post("/documents", json=_doc(), headers=auth_headers)
    assert created.status_code == 201, created.text
    doc = created.json()
    assert doc["status"] == "valid"
    assert doc["days_remaining"] == 200

    urgent = client.post(
        "/documents",
        json=_doc(
            type="travel_signature",
            label="Travel Signature",
            expiry_date=(TODAY + timedelta(days=10)).isoformat(),
            issue_date=(TODAY - timedelta(days=355)).isoformat(),
        ),
        headers=auth_headers,
    )
    assert urgent.json()["status"] == "urgent"

    dashboard = client.get("/dashboard", headers=auth_headers).json()
    assert dashboard["summary"] == {
        "valid": 1,
        "expiring_soon": 0,
        "urgent": 1,
        "expired": 0,
    }
    # Sorted by urgency (earliest expiry first).
    assert dashboard["documents"][0]["label"] == "Travel Signature"

    updated = client.put(
        f"/documents/{doc['id']}",
        json=_doc(expiry_date=(TODAY + timedelta(days=5)).isoformat()),
        headers=auth_headers,
    )
    assert updated.json()["status"] == "urgent"

    assert client.delete(
        f"/documents/{doc['id']}", headers=auth_headers
    ).status_code == 204
    assert len(client.get("/documents", headers=auth_headers).json()) == 1


def test_users_cannot_see_each_others_documents(client, auth_headers):
    created = client.post("/documents", json=_doc(), headers=auth_headers).json()
    other = client.post(
        "/auth/register",
        json={"email": "other@b.edu", "password": "password-123"},
    ).json()
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get("/documents", headers=other_headers).json() == []
    assert client.delete(
        f"/documents/{created['id']}", headers=other_headers
    ).status_code == 404


def test_validation_rejects_bad_dates(client, auth_headers):
    future_issue = _doc(issue_date=(TODAY + timedelta(days=1)).isoformat())
    assert client.post(
        "/documents", json=future_issue, headers=auth_headers
    ).status_code == 422

    expiry_before_issue = _doc(
        expiry_date=(TODAY - timedelta(days=400)).isoformat()
    )
    assert client.post(
        "/documents", json=expiry_before_issue, headers=auth_headers
    ).status_code == 422

    absurd_year = _doc(expiry_date="9999-01-01")
    assert client.post(
        "/documents", json=absurd_year, headers=auth_headers
    ).status_code == 422


def test_demo_login_seeds_varied_statuses(client):
    response = client.post("/auth/demo")
    assert response.status_code == 200
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    dashboard = client.get("/dashboard", headers=headers).json()
    assert len(dashboard["documents"]) == 6
    assert dashboard["summary"]["expired"] == 1
    assert dashboard["summary"]["urgent"] >= 1
    assert dashboard["summary"]["valid"] >= 1
