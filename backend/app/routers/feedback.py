"""Pilot feedback endpoints (ROADMAP Phase E step 2).

POST /feedback stores one feedback item for the signed-in student;
GET /feedback lists only that student's own items, newest first.
Submissions are rate-limited per account so the pilot inbox cannot
be flooded from one login.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import current_user
from ..models import User
from ..ratelimit import limiter
from ..schemas import FeedbackIn, FeedbackOut
from ..services.feedback import FeedbackRejected, list_feedback, submit_feedback

router = APIRouter(tags=["feedback"])


@router.post("/feedback", status_code=201, response_model=FeedbackOut)
def create_feedback(
    payload: FeedbackIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> FeedbackOut:
    limiter.check(f"feedback:{user.id}", limit=20, window_seconds=3600)
    try:
        row = submit_feedback(
            db, user, category=payload.category, message=payload.message
        )
    except FeedbackRejected as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None
    return FeedbackOut(
        id=row.id, category=row.category, message=row.message,
        created_at=row.created_at,
    )


@router.get("/feedback", response_model=list[FeedbackOut])
def get_feedback(
    user: User = Depends(current_user), db: Session = Depends(get_db)
) -> list[FeedbackOut]:
    return [
        FeedbackOut(
            id=row.id, category=row.category, message=row.message,
            created_at=row.created_at,
        )
        for row in list_feedback(db, user)
    ]
