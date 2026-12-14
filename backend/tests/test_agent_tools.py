"""Agent tool API: deterministic math, untrusted-argument validation,
ownership isolation, and the write-confirmation guardrail."""

import json
from datetime import date

import pytest

from app.database import SessionLocal
from app.models import Document, User
from app.services.agent_tools import TOOL_SPECS, ToolContext, ToolError, dispatch_tool

TODAY = date(2027, 1, 15)


@pytest.fixture()
def ctx(client):
    """Two students with dates; tools act for the first one."""
    db = SessionLocal()
    me = User(email="me@example.edu", hashed_password="x")
    other = User(email="other@example.edu", hashed_password="x")
    db.add_all([me, other])
    db.flush()
    travel = Document(
        user_id=me.id,
        type="travel_signature",
        label="Travel signature",
        expiry_date=date(2027, 3, 1),
    )
    passport = Document(
        user_id=me.id, type="passport", expiry_date=date(2028, 6, 1)
    )
    foreign = Document(
        user_id=other.id, type="passport", expiry_date=date(2027, 2, 1)
    )
    db.add_all([travel, passport, foreign])
    db.commit()
    context = ToolContext(db=db, user=me, today=TODAY)
    object.__setattr__(context, "travel_id", travel.id)
    object.__setattr__(context, "foreign_id", foreign.id)
    yield context
    db.close()


def test_specs_cover_every_tool_and_mark_writes():
    names = {spec["name"] for spec in TOOL_SPECS}
    assert names == {
        "get_documents",
        "days_until_expiry",
        "get_reminder_schedule",
        "get_renewal_guidance",
        "add_document_date",
    }
    writes = [s for s in TOOL_SPECS if not s["read_only"]]
    assert [s["name"] for s in writes] == ["add_document_date"]
    assert writes[0]["requires_confirmation"] is True
    json.dumps(TOOL_SPECS)  # specs must be handable to a model as JSON


def test_get_documents_computes_status_and_days_in_code(ctx):
    result = dispatch_tool(ctx, "get_documents")
    json.dumps(result)
    assert result["today"] == "2027-01-15"
    # Urgency order: travel signature (Mar) before passport (next year),
    # and the other student's passport never appears.
    assert [d["document_type"] for d in result["documents"]] == [
        "travel_signature",
        "passport",
    ]
    travel = result["documents"][0]
    assert travel["days_remaining"] == 45  # Jan 15 -> Mar 1, 2027
    assert travel["status"] == "expiring_soon"


def test_get_documents_filters_by_type(ctx):
    result = dispatch_tool(ctx, "get_documents", {"document_type": "passport"})
    assert len(result["documents"]) == 1
    assert result["documents"][0]["expiry_date"] == "2028-06-01"


def test_days_until_expiry_answers_travel_question(ctx):
    # "Am I okay to travel in March?" — signature expires Mar 1.
    before = dispatch_tool(
        ctx,
        "days_until_expiry",
        {"document_type": "travel_signature", "as_of": "2027-02-20"},
    )["results"][0]
    assert before["valid_on_as_of"] is True
    assert before["days_remaining"] == 9
    after = dispatch_tool(
        ctx,
        "days_until_expiry",
        {"document_id": ctx.travel_id, "as_of": "2027-03-15"},
    )["results"][0]
    assert after["valid_on_as_of"] is False
    assert after["status"] == "expired"
    assert after["days_remaining"] == -14


def test_days_until_expiry_requires_exactly_one_selector(ctx):
    with pytest.raises(ToolError):
        dispatch_tool(ctx, "days_until_expiry")
    with pytest.raises(ToolError):
        dispatch_tool(
            ctx,
            "days_until_expiry",
            {"document_id": ctx.travel_id, "document_type": "passport"},
        )
    with pytest.raises(ToolError, match="No tracked"):
        dispatch_tool(ctx, "days_until_expiry", {"document_type": "ead_card"})


def test_other_students_document_is_not_found(ctx):
    with pytest.raises(ToolError, match="not found"):
        dispatch_tool(ctx, "days_until_expiry", {"document_id": ctx.foreign_id})
    with pytest.raises(ToolError, match="not found"):
        dispatch_tool(
            ctx, "get_reminder_schedule", {"document_id": ctx.foreign_id}
        )


def test_guidance_carries_dso_disclaimer(ctx):
    result = dispatch_tool(
        ctx, "get_renewal_guidance", {"document_type": "travel_signature"}
    )
    assert "DSO" in result["disclaimer"]
    assert result["steps"]


def test_add_document_date_needs_confirmation_then_generates_reminders(ctx):
    args = {"document_type": "i20_program_end", "expiry_date": "2027-12-15"}
    with pytest.raises(ToolError, match="confirmation"):
        dispatch_tool(ctx, "add_document_date", args)
    # Nothing was written by the unconfirmed call.
    assert len(dispatch_tool(ctx, "get_documents")["documents"]) == 2

    result = dispatch_tool(ctx, "add_document_date", args, confirmed=True)
    created = result["created"]
    assert created["document_type"] == "i20_program_end"
    assert created["next_reminder_on"] == "2027-09-16"  # 90 days before
    schedule = dispatch_tool(
        ctx, "get_reminder_schedule", {"document_id": created["document_id"]}
    )
    assert [r["offset_days"] for r in schedule["reminders"]] == [
        90,
        60,
        30,
        14,
        7,
        1,
    ]


def test_untrusted_arguments_are_rejected(ctx):
    # Unknown tool, unknown argument (the document-number smuggling
    # path), missing required, bad enum, bad date, bool-as-int, and a
    # label hiding a document number.
    with pytest.raises(ToolError, match="Unknown tool"):
        dispatch_tool(ctx, "delete_everything")
    with pytest.raises(ToolError, match="dates, not documents"):
        dispatch_tool(
            ctx,
            "add_document_date",
            {
                "document_type": "passport",
                "expiry_date": "2030-01-01",
                "passport_number": "X1234567",
            },
            confirmed=True,
        )
    with pytest.raises(ToolError, match="Missing required"):
        dispatch_tool(ctx, "get_renewal_guidance")
    with pytest.raises(ToolError, match="document_type must be"):
        dispatch_tool(ctx, "get_documents", {"document_type": "green_card"})
    with pytest.raises(ToolError, match="valid YYYY-MM-DD"):
        dispatch_tool(
            ctx,
            "days_until_expiry",
            {"document_type": "passport", "as_of": "next March"},
        )
    with pytest.raises(ToolError, match="must be an integer"):
        dispatch_tool(ctx, "days_until_expiry", {"document_id": True})
    with pytest.raises(ToolError, match="document numbers"):
        dispatch_tool(
            ctx,
            "add_document_date",
            {
                "document_type": "custom",
                "expiry_date": "2028-01-01",
                "label": "SEVIS 123-456-7890",
            },
            confirmed=True,
        )
