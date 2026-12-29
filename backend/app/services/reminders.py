"""Reminder scheduling + outbox worker."""

import logging
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Document, Reminder, ReminderChannel, ReminderStatus, User
from .notifier import ConsoleNotifier, Notifier

logger = logging.getLogger("stayvalid.reminders")

ALLOWED_OFFSETS = (180, 120, 90, 60, 45, 30, 21, 14, 7, 3, 1, 0)

FINAL_WEEK_DAYS = 7


class ReminderTone:
    """How firmly one reminder speaks, chosen by days left.

    The levels reuse the status engine's thresholds (urgent <= 30,
    expiring soon <= 90) plus a final-week split at 7 days, so a
    reminder never sounds calmer or more alarmed than the dashboard's
    own status for the same date. ``action`` is general information
    only — what to do next in plain terms — never a rule about the
    student's own case; every body still ends with the DSO line.
    """

    def __init__(self, level: str, subject_prefix: str, action: str) -> None:
        self.level = level
        self.subject_prefix = subject_prefix
        self.action = action


def reminder_tone(days_remaining: int) -> ReminderTone:
    """Escalation tone for a reminder, from deterministic date math."""
    if days_remaining < 0:
        return ReminderTone(
            "expired",
            "Expired",
            "This date has passed. Contact your DSO promptly to talk "
            "through your options — do not rely on general guidance alone.",
        )
    if days_remaining <= FINAL_WEEK_DAYS:
        return ReminderTone(
            "final_week",
            "Final week",
            "Act this week: start the renewal now, and check the next "
            "step with your DSO if anything is unclear.",
        )
    if days_remaining <= 30:
        return ReminderTone(
            "urgent",
            "Urgent",
            "Act in the next few days: start the renewal and leave "
            "time for appointments and processing delays.",
        )
    if days_remaining <= 90:
        return ReminderTone(
            "approaching",
            "Coming up",
            "Plan the renewal now so there is time for appointments "
            "and processing.",
        )
    return ReminderTone(
        "early",
        "Heads up",
        "No rush today — note the date and plan when you will renew.",
    )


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
        owner = db.get(User, row.user_id)
        if owner is not None and owner.reminder_channel != ReminderChannel.email.value:
            # In-app only: the reminder stays due and visible in the
            # dashboard; no email is sent and nothing is marked sent.
            continue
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
    if owner.reminder_channel != ReminderChannel.email.value:
        # Defence in depth: even a direct caller must not email a
        # student who chose in-app only. The row stays due.
        return False
    label = document.label or document.type.replace("_", " ").title()
    days = (document.expiry_date - today).days
    when = (
        f"expires in {days} day(s) on {document.expiry_date.isoformat()}"
        if days >= 0
        else f"expired on {document.expiry_date.isoformat()}"
    )
    tone = reminder_tone(days)
    try:
        notifier.notify(
            to_email=owner.email,
            subject=f"StayValid: {tone.subject_prefix}: {label} {when}",
            body=(
                f"Your {label} {when}. {tone.action} "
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


def snooze_reminder(
    db: Session, row: Reminder, days: int, today: date
) -> Reminder:
    """Push one open reminder ``days`` into the future.

    Snoozing counts from today (not from the old remind-on date): a
    student who snoozes a reminder that came due last week wants the
    nudge again in ``days`` days, not in the past. Only open reminders
    (pending/due) can be snoozed — sent or acknowledged ones are
    history. The caller commits.
    """
    if row.status not in (ReminderStatus.pending.value, ReminderStatus.due.value):
        raise ValueError("Only an open reminder can be snoozed.")
    row.remind_on = today + timedelta(days=days)
    row.status = ReminderStatus.pending.value
    db.flush()
    return row


def acknowledge_reminder(
    db: Session,
    row: Reminder,
    today: date,
    new_expiry_date: date | None = None,
) -> tuple[Document, int, bool]:
    """Confirm "I renewed it" for a reminder's document.

    With ``new_expiry_date`` (must be in the future): the document's
    expiry is updated and its reminders are regenerated from the new
    date — the old open reminders are replaced by the fresh schedule.
    Without one: every open reminder for the document is marked
    ``acknowledged`` — the nagging stops, the rows stay as history.
    Returns ``(document, reminders_stopped, rescheduled)``. The
    caller commits.
    """
    document = db.get(Document, row.document_id)
    if document is None:
        raise ValueError("That reminder's document no longer exists.")
    open_rows = [
        r
        for r in document.reminders
        if r.status in (ReminderStatus.pending.value, ReminderStatus.due.value)
    ]
    if new_expiry_date is not None:
        if new_expiry_date <= today:
            raise ValueError("The new expiry date must be in the future.")
        stopped = len(open_rows)
        document.expiry_date = new_expiry_date
        document.updated_at = datetime.now(timezone.utc)
        db.flush()
        regenerate_reminders(db, document, today)
        return document, stopped, True
    for open_row in open_rows:
        open_row.status = ReminderStatus.acknowledged.value
    db.flush()
    return document, len(open_rows), False
