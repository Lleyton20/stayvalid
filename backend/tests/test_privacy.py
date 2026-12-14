"""Dates, not documents — enforced, not just promised."""

from datetime import date, timedelta

from app.database import Base

FORBIDDEN = (
    "passport_number",
    "sevis",
    "visa_number",
    "ead_number",
    "document_number",
    "photo",
    "image",
    "scan",
)


def test_schema_has_no_identifier_columns():
    for table in Base.metadata.tables.values():
        for column in table.columns:
            for word in FORBIDDEN:
                assert word not in column.name.lower(), (
                    f"{table.name}.{column.name} looks like a document "
                    "identifier — StayValid stores dates, not documents."
                )


def test_api_rejects_identifier_fields(client, auth_headers):
    payload = {
        "type": "passport",
        "label": "Passport",
        "expiry_date": (date.today() + timedelta(days=300)).isoformat(),
        "passport_number": "X1234567",
    }
    response = client.post("/documents", json=payload, headers=auth_headers)
    assert response.status_code == 422

    payload = {
        "type": "i20_program_end",
        "expiry_date": (date.today() + timedelta(days=300)).isoformat(),
        "sevis_id": "N0001234567",
    }
    response = client.post("/documents", json=payload, headers=auth_headers)
    assert response.status_code == 422


def test_notes_reject_document_numbers(client, auth_headers):
    payload = {
        "type": "passport",
        "label": "Passport",
        "expiry_date": (date.today() + timedelta(days=300)).isoformat(),
        "notes": "number is 123456789",
    }
    response = client.post("/documents", json=payload, headers=auth_headers)
    assert response.status_code == 422
    assert "dates, not documents" in response.text
