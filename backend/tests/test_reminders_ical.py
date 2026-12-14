from datetime import date, timedelta

from app.services.ical import build_ics
from app.services.reminders import schedule_for

TODAY = date.today()


def _create(client, headers, days=100):
    response = client.post(
        "/documents",
        json={
            "type": "ead_card",
            "label": "EAD Card",
            "expiry_date": (TODAY + timedelta(days=days)).isoformat(),
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_schedule_for_offsets():
    expiry = date(2027, 6, 1)
    schedule = schedule_for(expiry, [90, 30, 1])
    assert schedule == [
        (90, date(2027, 3, 3)),
        (30, date(2027, 5, 2)),
        (1, date(2027, 5, 31)),
    ]


def test_reminders_created_with_document(client, auth_headers):
    _create(client, auth_headers, days=100)
    reminders = client.get("/reminders", headers=auth_headers).json()
    assert [r["offset_days"] for r in reminders] == [90, 60, 30, 14, 7, 1]
    assert all(r["status"] == "pending" for r in reminders)


def test_due_reminders_sent_once(client, auth_headers):
    # Expiry in 10 days: 90/60/30/14-day reminders are already due.
    _create(client, auth_headers, days=10)
    reminders = client.get("/reminders", headers=auth_headers).json()
    due = [r for r in reminders if r["status"] == "due"]
    assert len(due) == 4

    first = client.post("/reminders/process", headers=auth_headers).json()
    assert first["sent"] == 4
    second = client.post("/reminders/process", headers=auth_headers).json()
    assert second["sent"] == 0  # idempotent: never re-send

    after = client.get("/reminders", headers=auth_headers).json()
    assert sum(1 for r in after if r["status"] == "sent") == 4


def test_reminder_settings_regenerate(client, auth_headers):
    _create(client, auth_headers, days=200)
    updated = client.put(
        "/settings/reminders",
        json={"offsets": [30, 7]},
        headers=auth_headers,
    )
    assert updated.json()["reminder_offsets"] == [30, 7]
    reminders = client.get("/reminders", headers=auth_headers).json()
    assert [r["offset_days"] for r in reminders] == [30, 7]

    bad = client.put(
        "/settings/reminders", json={"offsets": [13]}, headers=auth_headers
    )
    assert bad.status_code == 422


def test_ical_export(client, auth_headers):
    _create(client, auth_headers, days=100)
    response = client.get("/export/ical", headers=auth_headers)
    assert response.status_code == 200
    assert "text/calendar" in response.headers["content-type"]
    body = response.text
    assert body.startswith("BEGIN:VCALENDAR")
    assert body.count("BEGIN:VEVENT") == 7  # 1 expiry + 6 reminders
    assert "EAD Card expires" in body
    assert "\r\n" in body  # RFC 5545 line endings


def test_ical_escapes_text():
    class FakeDoc:
        id = 1
        type = "custom"
        label = "Visa, stamp; renewal"
        expiry_date = date(2027, 1, 1)

    ics = build_ics([FakeDoc()], [30])
    assert "Visa\\, stamp\\; renewal expires" in ics


def test_guidance_has_disclaimer(client):
    response = client.get("/guidance/travel_signature")
    assert response.status_code == 200
    body = response.json()
    assert "12 months" in body["summary"]
    assert "not legal or immigration advice" in body["disclaimer"]
