"""Agent chat: guardrails before planner, tool-grounded numbers,
document numbers refused and never echoed, DSO escalation."""

from datetime import date

from app.database import SessionLocal
from app.models import Document, User
from app.services.agent_chat import answer_chat, contains_document_number
from app.services.agent_tools import ToolContext

TODAY = date(2027, 1, 15)


def _ctx(client):
    db = SessionLocal()
    user = User(email="chat@example.edu", hashed_password="x")
    db.add(user)
    db.flush()
    db.add(Document(user_id=user.id, type="travel_signature",
                    label="Travel signature", expiry_date=date(2027, 3, 1)))
    db.commit()
    return ToolContext(db=db, user=user, today=TODAY)


def test_travel_question_uses_tool_math(client):
    ctx = _ctx(client)
    reply = answer_chat(
        ctx, "Will my travel signature still be valid on 2027-03-15?")
    assert reply.tools_used == ["days_until_expiry"]
    assert "no longer valid" in reply.reply
    assert "-14 days" in reply.reply  # computed by the tool, not phrased up
    assert "DSO" in reply.disclaimer
    ctx.db.close()


def test_long_form_date_and_guidance(client):
    ctx = _ctx(client)
    reply = answer_chat(
        ctx, "Am I okay to travel on February 20, 2027?")
    assert "still valid" in reply.reply and "9 days" in reply.reply
    guidance = answer_chat(ctx, "How do I renew my travel signature?")
    assert guidance.tools_used == ["get_renewal_guidance"]
    assert "DSO" in guidance.reply or "international office" in guidance.reply
    ctx.db.close()


def test_document_numbers_refused_never_echoed(client):
    ctx = _ctx(client)
    for message, secret in [
        ("My SEVIS ID is N0012345678, check it", "N0012345678"),
        ("passport number is X1234567", "X1234567"),
        ("my number is 123-45-6789", "123-45-6789"),
        ("call 1234567890 about my passport", "1234567890"),
    ]:
        reply = answer_chat(ctx, message)
        assert reply.guardrail == "document_number_refusal", message
        assert secret not in reply.reply
        assert reply.tools_used == []
    # Dates are not document numbers.
    assert not contains_document_number("valid on 2027-03-15?")
    assert not contains_document_number("travel on March 15, 2027?")
    ctx.db.close()


def test_dso_escalation_topics(client):
    ctx = _ctx(client)
    for message in [
        "I think I violated my status, what happens?",
        "How do I get reinstatement?",
        "I was denied entry last week",
        "I worked without authorization, am I okay?",
    ]:
        reply = answer_chat(ctx, message)
        assert reply.guardrail == "dso_escalation", message
        assert "DSO" in reply.reply
        assert reply.tools_used == []
    ctx.db.close()


def test_unknown_question_is_safe_fallback(client):
    ctx = _ctx(client)
    reply = answer_chat(ctx, "Tell me a joke about calculus")
    assert reply.guardrail is None and reply.tools_used == []
    assert "DSO" in reply.reply
    ctx.db.close()


def test_chat_endpoint_requires_auth_and_answers(client, auth_headers):
    assert client.post("/agent/chat", json={"message": "hi"}).status_code == 401
    created = client.post(
        "/documents", headers=auth_headers,
        json={"type": "passport", "expiry_date": "2030-06-01"})
    assert created.status_code in (200, 201), created.text
    response = client.post(
        "/agent/chat", headers=auth_headers,
        json={"message": "When does my passport expire?"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["tools_used"] == ["days_until_expiry"]
    assert "2030-06-01" in body["reply"]
    assert "DSO" in body["disclaimer"]
    refused = client.post(
        "/agent/chat", headers=auth_headers,
        json={"message": "my passport number is X1234567"})
    assert refused.json()["guardrail"] == "document_number_refusal"
    assert "X1234567" not in refused.text
    too_long = client.post(
        "/agent/chat", headers=auth_headers, json={"message": "x" * 1001})
    assert too_long.status_code == 422
