from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import current_user
from ..models import Document, Reminder, User
from ..schemas import ReminderOut, ReminderSettingsIn, TimezoneSettingsIn, UserOut
from ..services.notifier import get_notifier
from ..services.reminders import process_due_reminders, refresh_due, regenerate_reminders

router = APIRouter(tags=["reminders"])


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
    out = []
    for row in rows:
        doc = db.get(Document, row.document_id)
        out.append(
            ReminderOut(
                id=row.id,
                document_id=row.document_id,
                document_label=(doc.label or doc.type) if doc else "",
                offset_days=row.offset_days,
                remind_on=row.remind_on,
                status=row.status,
            )
        )
    return out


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
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        reminder_offsets=user.offsets,
        timezone=user.timezone or "UTC",
    )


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
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        reminder_offsets=user.offsets,
        timezone=user.timezone or "UTC",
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
