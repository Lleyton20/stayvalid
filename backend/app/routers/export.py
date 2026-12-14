from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import current_user
from ..models import Document, User
from ..services.guidance import guidance_for
from ..services.ical import build_ics

router = APIRouter(tags=["export"])


@router.get("/export/ical")
def export_ical(
    user: User = Depends(current_user), db: Session = Depends(get_db)
) -> Response:
    docs = db.scalars(
        select(Document)
        .where(Document.user_id == user.id)
        .order_by(Document.expiry_date)
    ).all()
    return Response(
        content=build_ics(list(docs), user.offsets),
        media_type="text/calendar",
        headers={
            "Content-Disposition": 'attachment; filename="stayvalid.ics"'
        },
    )


@router.get("/guidance/{document_type}")
def guidance(document_type: str) -> dict:
    return guidance_for(document_type)
