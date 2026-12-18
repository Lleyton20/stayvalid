"""Account self-service: data export and complete deletion.

Phase C step 5. Export is a JSON download of everything the account
holds (see services/account.py for what is deliberately excluded).
Deletion is destructive and irreversible, so it requires the account
password — a stolen access token alone must not be able to erase an
account — and it removes the user row, whose cascades remove every
document, reminder, and refresh token with it.
"""

import json

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import current_user
from ..models import User
from ..ratelimit import limiter
from ..schemas import AccountDeleteIn
from ..security import verify_password
from ..services.account import build_account_export

router = APIRouter(tags=["account"])

REFRESH_COOKIE = "stayvalid_refresh"


@router.get("/account/export")
def export_account(
    user: User = Depends(current_user), db: Session = Depends(get_db)
) -> Response:
    payload = build_account_export(db, user)
    return Response(
        content=json.dumps(payload, indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="stayvalid-export.json"',
            "Cache-Control": "no-store",
        },
    )


@router.delete("/account", status_code=204)
def delete_account(
    payload: AccountDeleteIn,
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> None:
    limiter.check(f"account-delete:{user.id}", limit=5, window_seconds=300)
    if not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Password does not match this account."
        )
    db.delete(user)
    db.commit()
    response.delete_cookie(REFRESH_COOKIE, path="/auth")
    response.headers["Cache-Control"] = "no-store"
