from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import current_user
from ..models import Document, ReminderStatus, User
from ..schemas import DashboardOut, DocumentIn, DocumentOut
from ..services.reminders import regenerate_reminders
from ..services.status import compute_status, days_remaining

router = APIRouter(tags=["documents"])

MAX_DOCUMENTS_PER_USER = 100


def to_out(doc: Document, today: date) -> DocumentOut:
    upcoming = [
        r.remind_on
        for r in doc.reminders
        if r.status in (ReminderStatus.pending.value, ReminderStatus.due.value)
        and r.remind_on >= today
    ]
    return DocumentOut(
        id=doc.id,
        type=doc.type,
        label=doc.label,
        expiry_date=doc.expiry_date,
        issue_date=doc.issue_date,
        notes=doc.notes,
        status=compute_status(doc.expiry_date, today).value,
        days_remaining=days_remaining(doc.expiry_date, today),
        next_reminder_on=min(upcoming) if upcoming else None,
    )


def _owned(db: Session, user: User, document_id: int) -> Document:
    doc = db.get(Document, document_id)
    if doc is None or doc.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return doc


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(
    user: User = Depends(current_user), db: Session = Depends(get_db)
) -> DashboardOut:
    today = date.today()
    docs = db.scalars(
        select(Document)
        .where(Document.user_id == user.id)
        .order_by(Document.expiry_date)
    ).all()
    out = [to_out(d, today) for d in docs]
    summary = {"valid": 0, "expiring_soon": 0, "urgent": 0, "expired": 0}
    for item in out:
        summary[item.status] += 1
    return DashboardOut(summary=summary, documents=out)


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(
    user: User = Depends(current_user), db: Session = Depends(get_db)
) -> list[DocumentOut]:
    today = date.today()
    docs = db.scalars(
        select(Document)
        .where(Document.user_id == user.id)
        .order_by(Document.expiry_date)
    ).all()
    return [to_out(d, today) for d in docs]


@router.post("/documents", response_model=DocumentOut, status_code=201)
def create_document(
    payload: DocumentIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> DocumentOut:
    today = date.today()
    existing = db.scalars(
        select(Document).where(Document.user_id == user.id)
    ).all()
    if len(existing) >= MAX_DOCUMENTS_PER_USER:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Document limit reached for this account.",
        )
    doc = Document(
        user_id=user.id,
        type=payload.type.value,
        label=payload.label.strip(),
        expiry_date=payload.expiry_date,
        issue_date=payload.issue_date,
        notes=payload.notes,
    )
    db.add(doc)
    db.flush()
    regenerate_reminders(db, doc, today)
    db.commit()
    db.refresh(doc)
    return to_out(doc, today)


@router.put("/documents/{document_id}", response_model=DocumentOut)
def update_document(
    document_id: int,
    payload: DocumentIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> DocumentOut:
    today = date.today()
    doc = _owned(db, user, document_id)
    doc.type = payload.type.value
    doc.label = payload.label.strip()
    doc.expiry_date = payload.expiry_date
    doc.issue_date = payload.issue_date
    doc.notes = payload.notes
    db.flush()
    regenerate_reminders(db, doc, today)
    db.commit()
    db.refresh(doc)
    return to_out(doc, today)


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(
    document_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> None:
    db.delete(_owned(db, user, document_id))
    db.commit()
