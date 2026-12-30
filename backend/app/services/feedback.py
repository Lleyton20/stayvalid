"""Pilot feedback loop (ROADMAP Phase E step 2).

A student can tell StayValid what confused them, what broke, or what
they wish it did — from inside the app, without emailing anyone.
Feedback is the student's own data: it is stored under their account,
listed back to them only, included in their account export, and
deleted with their account (cascade), exactly like their dates.

Guardrail: feedback is free text, so the agent's document-number
detector runs before anything is stored. A message that looks like it
contains a passport/SEVIS/SSN-style number is refused outright — it is
never stored and never echoed back. Dates are not numbers in that
sense and pass, matching the agent chat rule.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Feedback, User
from .agent_chat import contains_document_number

FEEDBACK_CATEGORIES = ("confused", "bug", "idea", "other")


class FeedbackRejected(ValueError):
    """The message must not be stored (document-number guardrail)."""


def submit_feedback(
    db: Session, user: User, *, category: str, message: str
) -> Feedback:
    cleaned = message.strip()
    if contains_document_number(cleaned):
        raise FeedbackRejected(
            "Please do not include passport, SEVIS, or other document "
            "numbers in feedback. StayValid stores dates, not documents."
        )
    row = Feedback(user_id=user.id, category=category, message=cleaned)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def list_feedback(db: Session, user: User) -> list[Feedback]:
    """The student's own feedback, newest first. Nobody else's."""
    return list(
        db.scalars(
            select(Feedback)
            .where(Feedback.user_id == user.id)
            .order_by(Feedback.created_at.desc(), Feedback.id.desc())
        ).all()
    )
