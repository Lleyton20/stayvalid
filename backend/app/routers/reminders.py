from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import current_user
from ..models import Document, Reminder, User
from ..schemas import (
    AcknowledgeIn,
    AcknowledgeOut,
    ReminderOut,
    ReminderPreferencesIn,
    ReminderSettingsIn,
    SnoozeIn,
    TimezoneSettingsIn,
    UserOut,
)
from ..services.notifier import get_notifier
from ..services.reminders import (
    acknowledge_reminder,
    process_due_reminders,
    refresh_due,
    regenerate_reminders,
    snooze_reminder,
)

router = APIRouter(tags=["reminders"])


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        reminder_offsets=user.offsets,
        timezone=user.timezone or "UTC",
        reminder_channel=user.reminder_channel or "email",
        quiet_start=user.quiet_start,
        quiet_end=user.quiet_end,
    )


def _reminder_out(db: Session, row: Reminder) -> ReminderOut:
    doc = db.get(Document, row.document_id)
    return ReminderOut(
        id=row.id,
        document_id=row.document_id,
        document_label=(doc.label or doc.type) if doc else "",
        offset_days=row.offset_days,
        remind_on=row.remind_on,
        status=row.status,
    )


def _own_reminder(db: Session, user: User, reminder_id: int) -> Reminder:
    row = db.get(Reminder, reminder_id)
    if row is None or row.user_id != user.id:
        # Another student's reminder is indistinguishable from a
        # missing one — never leak that it exists.
        raise HTTPException(status_code=404, detail="Reminder not found.")
    return row


@router.get("/reminders", response_model=list[ReminderOut])
def list_reminders(
    user: User = Depends(current_user), db: Session = Depends(get_db)
) -> list[ReminderOut]:
    refresh_due(db, date.today())
    db.commit()
    rows = db.scalars(
        select(Reminder)
        .where(Reminder.user_id == user.id)
        .order_by(Reminder.remind_on)
    ).all()
    return [_reminder_out(db, row) for row in rows]


@router.put("/settings/reminders", response_model=UserOut)
def update_reminder_settings(
    payload: ReminderSettingsIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    user.reminder_offsets = ",".join(str(o) for o in payload.offsets)
    today = date.today()
    for doc in user.documents:
        regenerate_reminders(db, doc, today)
    db.commit()
    db.refresh(user)
    return _user_out(user)


@router.put("/settings/timezone", response_model=UserOut)
def update_timezone_settings(
    payload: TimezoneSettingsIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    """Set the timezone the reminder scheduler uses for this user.

    The name is validated against the IANA database in the schema, so
    what is stored here is always a zone `local_today` can resolve.
    """
    user.timezone = payload.timezone
    db.commit()
    db.refresh(user)
    return _user_out(user)


@router.put("/settings/preferences", response_model=UserOut)
def update_reminder_preferences(
    payload: ReminderPreferencesIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    """Set the reminder channel and quiet hours (Phase B step 4).

    Channel `in_app` means due reminders wait in the dashboard and no
    email is ever sent; quiet hours defer email delivery to the first
    scheduler tick after the window ends, in the student's timezone.
    """
    user.reminder_channel = payload.channel
    user.quiet_start = payload.quiet_start
    user.quiet_end = payload.quiet_end
    db.commit()
    db.refresh(user)
    return _user_out(user)


@router.post("/reminders/{reminder_id}/snooze", response_model=ReminderOut)
def snooze(
    reminder_id: int,
    payload: SnoozeIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> ReminderOut:
    """Push one open reminder a few days out (1–30, from today)."""
    row = _own_reminder(db, user, reminder_id)
    try:
        snooze_reminder(db, row, payload.days, date.today())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    db.refresh(row)
    return _reminder_out(db, row)


@router.post(
    "/reminders/{reminder_id}/acknowledge", response_model=AcknowledgeOut
)
def acknowledge(
    reminder_id: int,
    payload: AcknowledgeIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> AcknowledgeOut:
    """Confirm "I renewed it" for this reminder's document.

    With a new expiry date the document is updated and re-scheduled;
    without one, its open reminders are acknowledged and stop.
    """
    row = _own_reminder(db, user, reminder_id)
    try:
        document, stopped, rescheduled = acknowledge_reminder(
            db, row, date.today(), new_expiry_date=payload.new_expiry_date
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return AcknowledgeOut(
        document_id=document.id,
        expiry_date=document.expiry_date,
        reminders_stopped=stopped,
        rescheduled=rescheduled,
    )


@router.post("/reminders/process")
def process_reminders(
    user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    """Run the outbox worker for the caller's own reminders only.

    In production a scheduled job runs the global worker; this endpoint
    exists for the demo and must never let one user trigger (or count)
    another user's reminders.
    """
    sent = process_due_reminders(
        db, date.today(), notifier=get_notifier(), user_id=user.id
    )
    return {"sent": sent}
