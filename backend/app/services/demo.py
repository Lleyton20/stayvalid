"""Demo seed: a sample student whose dates always span every status.

Dates are computed relative to today on each demo login, so the
dashboard a reviewer sees is never stale. Sample data only — no real
person, no real document dates.
"""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Document, User
from ..security import hash_password
from .reminders import regenerate_reminders

DEMO_EMAIL = "demo@stayvalid.app"
DEMO_PASSWORD = "demo-password-123"

# (type, label, expiry offset in days, issue offset in days, notes)
_SAMPLE = [
    ("passport", "Passport", 412, -1400, "Renew via home-country consulate."),
    ("f1_visa", "F-1 Visa", 74, -700, "Ask DSO before planning travel."),
    ("i20_program_end", "I-20 Program End", 21, -900, "Confirm completion term with advisor."),
    ("travel_signature", "Travel Signature", -4, -369, "Get a fresh signature before travel."),
    ("ead_card", "EAD Card", 45, -320, "Check renewal window with DSO."),
    ("drivers_license", "State ID", 190, -540, "Renew at DMV with I-20 + passport."),
]


def ensure_demo_user(db: Session, today: date | None = None) -> User:
    today = today or date.today()
    user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
    if user is None:
        user = User(
            email=DEMO_EMAIL,
            display_name="Demo Student",
            hashed_password=hash_password(DEMO_PASSWORD),
        )
        db.add(user)
        db.flush()
    # Refresh sample documents so urgency levels are always varied.
    for doc in list(user.documents):
        db.delete(doc)
    db.flush()
    for doc_type, label, expiry_off, issue_off, notes in _SAMPLE:
        doc = Document(
            user_id=user.id,
            type=doc_type,
            label=label,
            expiry_date=today + timedelta(days=expiry_off),
            issue_date=today + timedelta(days=issue_off),
            notes=notes,
        )
        db.add(doc)
        db.flush()
        regenerate_reminders(db, doc, today)
    db.commit()
    db.refresh(user)
    return user
