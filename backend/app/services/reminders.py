"""Reminder scheduling + outbox worker."""

import logging
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Document, Reminder, ReminderStatus, User
from .notifier import ConsoleNotifier, Notifier

logger = logging.getLogger("stayvalid.reminders")

ALLOWED_OFFSETS = (180, 120, 90, 60, 45, 30, 21, 14, 7, 3, 1, 0)


def schedule_for(expiry: date, offsets: list[int]) -> list[tuple[int, date]]:
    """(offset_days, remind_on) pairs for an expiry date."""
    return [(o, expiry - timedelta(days=o)) for o in sorted(set(offsets), reverse=True)]


def regenerate_reminders(db: Session, document: Document, today: date) -> None:
    """Rebuild unsent reminders for a document from the owner's offsets.

    Sent reminders are history and are kept; pending/due ones are
    replaced so edits to the expiry date never leave stale nudges.
    """
    owner = db.get(User, document.user_id)
    offsets = owner.offsets if owner else []
    for old in list(document.reminders):
        if old.status in (ReminderStatus.pending.value, ReminderStatus.due.value):
            db.delete(old)
    db.flush()
    for offset, remind_on in schedule_for(document.expiry_date, offsets):
        status = (
            ReminderStatus.due.value
            if remind_on <= today
            else ReminderStatus.pending.value
        )
        db.add(
            Reminder(
                user_id=document.user_id,
                document_id=document.id,
                offset_days=offset,
                remind_on=remind_on,
                status=status,
            )
        )


def refresh_due(db: Session, today: date, user_id: int | None = None) -> int:
    """Flip pending reminders whose date has arrived to due."""
    query = select(Reminder).where(
        Reminder.status == ReminderStatus.pending.value,
        Reminder.remind_on <= today,
    )
    if user_id is not None:
        query = query.where(Reminder.user_id == user_id)
    rows = db.scalars(query).all()
    for row in rows:
        row.status = ReminderStatus.due.value
    # Sessions are configured autoflush=False, so flush explicitly:
    # callers that query for due rows in the same run (the outbox
    # worker, the scheduler) must see the flips they just made.
    db.flush()
    return len(rows)


def process_due_reminders(
    db: Session,
    today: date,
    notifier: Notifier | None = None,
    user_id: int | None = None,
) -> int:
    """Send every due reminder through the notifier; mark sent after.

    Returns the number sent. Safe to run repeatedly (idempotent):
    sent rows are never re-sent. A reminder whose delivery raises
    stays ``due`` — it is retried on the next run, and one failing
    reminder never blocks the rest of the batch.
    """
    notifier = notifier or ConsoleNotifier()
    refresh_due(db, today, user_id=user_id)
    query = (
        select(Reminder)
        .where(Reminder.status == ReminderStatus.due.value)
        .order_by(Reminder.remind_on)
    )
    if user_id is not None:
        query = query.where(Reminder.user_id == user_id)
    rows = db.scalars(query).all()
    sent = 0
    for row in rows:
        if deliver_reminder(db, row, today, notifier):
            sent += 1
    db.commit()
    return sent


def deliver_reminder(
    db: Session, row: Reminder, today: date, notifier: Notifier
) -> bool:
    """Deliver one due reminder; mark it sent only on acceptance.

    Returns True when the reminder was sent. On a delivery error the
    row stays ``due`` (retryable) and False is returned — the caller
    decides whether to continue the batch (direct path) or release
    the queue claim (queue path). A row whose document or owner has
    vanished is cancelled and returns False. The caller commits.
    """
    document = db.get(Document, row.document_id)
    owner = db.get(User, row.user_id)
    if document is None or owner is None:
        row.status = ReminderStatus.cancelled.value
        return False
    label = document.label or document.type.replace("_", " ").title()
    days = (document.expiry_date - today).days
    when = (
        f"expires in {days} day(s) on {document.expiry_date.isoformat()}"
        if days >= 0
        else f"expired on {document.expiry_date.isoformat()}"
    )
    try:
        notifier.notify(
            to_email=owner.email,
            subject=f"StayValid: {label} {when}",
            body=(
                f"Your {label} {when}. "
                "Open StayValid for renewal guidance, and confirm "
                "next steps with your DSO."
            ),
        )
    except Exception:
        # Delivery failed (e.g. provider down after retries): leave
        # the row due for the next run — never mark it sent. Log the
        # reminder id only, never the recipient or body.
        logger.warning("reminder %d delivery failed; left due for retry", row.id)
        return False
    row.status = ReminderStatus.sent.value
    row.sent_at = datetime.now(timezone.utc)
    return True
