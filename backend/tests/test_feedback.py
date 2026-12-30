"""Pilot feedback loop (Phase E step 2): submit, list own, guardrails."""

from app.ratelimit import limiter


def _submit(client, headers, category="confused", message="The travel signature date confused me."):
    return client.post(
        "/feedback", json={"category": category, "message": message}, headers=headers
    )


def test_submit_and_list_own_feedback(client, auth_headers):
    created = _submit(client, auth_headers)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["category"] == "confused"
    assert body["message"] == "The travel signature date confused me."
    assert body["created_at"]

    second = _submit(client, auth_headers, "idea", "A weekly summary would help me.")
    assert second.status_code == 201

    listed = client.get("/feedback", headers=auth_headers)
    assert listed.status_code == 200
    rows = listed.json()
    assert [r["category"] for r in rows] == ["idea", "confused"]  # newest first


def test_feedback_requires_auth(client):
    assert client.post(
        "/feedback", json={"category": "bug", "message": "It broke on save."}
    ).status_code == 401
    assert client.get("/feedback").status_code == 401


def test_feedback_is_private_to_its_owner(client, auth_headers):
    assert _submit(client, auth_headers).status_code == 201
    other = client.post(
        "/auth/register",
        json={
            "email": "other@example.edu",
            "password": "correct-horse-9",
            "display_name": "Other Student",
        },
    )
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    assert client.get("/feedback", headers=other_headers).json() == []


def test_unknown_category_and_short_message_rejected(client, auth_headers):
    assert _submit(client, auth_headers, "rant", "A long enough message.").status_code == 422
    assert _submit(client, auth_headers, "bug", "hi").status_code == 422
    assert _submit(client, auth_headers, "bug", "     ").status_code == 422
    assert client.get("/feedback", headers=auth_headers).json() == []


def test_document_number_in_feedback_is_refused_and_never_stored(client, auth_headers):
    sevis = _submit(client, auth_headers, "other", "My SEVIS ID is N0001234567 please help.")
    assert sevis.status_code == 422
    assert "N0001234567" not in sevis.text
    digits = _submit(client, auth_headers, "other", "Call me about 1234567890 please.")
    assert digits.status_code == 422
    assert client.get("/feedback", headers=auth_headers).json() == []


def test_date_in_feedback_is_allowed(client, auth_headers):
    ok = _submit(
        client, auth_headers, "confused",
        "My passport expires on 2027-03-01 and I am unsure what to do.",
    )
    assert ok.status_code == 201, ok.text


def test_feedback_appears_in_account_export(client, auth_headers):
    assert _submit(client, auth_headers, "bug", "The calendar export failed once.").status_code == 201
    exported = client.get("/account/export", headers=auth_headers)
    assert exported.status_code == 200
    payload = exported.json()
    assert [f["category"] for f in payload["feedback"]] == ["bug"]
    assert payload["feedback"][0]["message"] == "The calendar export failed once."


def test_feedback_is_rate_limited_per_account(client, auth_headers):
    limiter.reset()
    for i in range(20):
        assert _submit(client, auth_headers, "other", f"Feedback number {i} here.").status_code == 201
    assert _submit(client, auth_headers, "other", "One feedback too many.").status_code == 429
