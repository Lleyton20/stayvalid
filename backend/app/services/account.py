"""Account data export (Phase C step 5).

A student can download everything StayValid holds about them. By
design that export is small — dates, not documents — and it must never
contain credential material: no password hash and no refresh-token
hashes are exported, because neither is the student's data to carry
around and both would turn a downloaded file into a secret.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Document, Feedback, Reminder, User

EXPORT_FORMAT = "stayvalid-account-export-v1"


def build_account_export(db: Session, user: User) -> dict:
    documents = db.scalars(
        select(Document)
        .where(Document.user_id == user.id)
        .order_by(Document.expiry_date, Document.id)
    ).all()
    reminders = db.scalars(
        select(Reminder)
        .where(Reminder.user_id == user.id)
        .order_by(Reminder.remind_on, Reminder.id)
    ).all()
    feedback = db.scalars(
        select(Feedback)
        .where(Feedback.user_id == user.id)
        .order_by(Feedback.created_at, Feedback.id)
    ).all()
    return {
        "format": EXPORT_FORMAT,
        "account": {
            "email": user.email,
            "display_name": user.display_name,
            "created_at": user.created_at.isoformat() if user.created_at else None,
            "timezone": user.timezone or "UTC",
            "reminder_offsets": user.offsets,
            "reminder_channel": user.reminder_channel or "email",
            "quiet_start": user.quiet_start,
            "quiet_end": user.quiet_end,
        },
        "documents": [
            {
                "id": doc.id,
                "type": doc.type,
                "label": doc.label,
                "expiry_date": doc.expiry_date.isoformat(),
                "issue_date": doc.issue_date.isoformat() if doc.issue_date else None,
                "notes": doc.notes,
                "created_at": doc.created_at.isoformat() if doc.created_at else None,
                "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
            }
            for doc in documents
        ],
        "reminders": [
            {
                "id": rem.id,
                "document_id": rem.document_id,
                "offset_days": rem.offset_days,
                "remind_on": rem.remind_on.isoformat(),
                "status": rem.status,
                "sent_at": rem.sent_at.isoformat() if rem.sent_at else None,
            }
            for rem in reminders
        ],
        "feedback": [
            {
                "id": item.id,
                "category": item.category,
                "message": item.message,
                "created_at": item.created_at.isoformat() if item.created_at else None,
            }
            for item in feedback
        ],
        "not_included": (
            "StayValid stores no document numbers or images by design. "
            "Password hashes and session tokens are credential material "
            "and are never exported."
        ),
    }
