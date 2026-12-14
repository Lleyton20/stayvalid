from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from .database import get_db
from .models import User
from .security import decode_access_token


def current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Missing bearer token."
        )
    claims = decode_access_token(authorization.split(" ", 1)[1].strip())
    if claims is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token.")
    try:
        user_id = int(claims["sub"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Invalid token."
        ) from None
    user = db.get(User, user_id)
    # token_version mismatch = sessions were revoked after this JWT was
    # minted (logout-everywhere / password change). Reject immediately,
    # don't wait for the 30-minute expiry.
    if user is None or claims.get("tv") != user.token_version:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token.")
    return user
