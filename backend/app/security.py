"""Password hashing and access-token minting/verification.

Access tokens are short-lived JWTs (30 minutes by default) kept in
frontend memory only. Long-lived sessions use rotating refresh tokens
in an httpOnly cookie — see services/sessions.py. Nothing long-lived
ever sits in localStorage, where any XSS could steal it.
"""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from .config import settings

_hasher = PasswordHasher()

# Verified against when a login email does not exist, so "no such user"
# takes the same time as "wrong password" (no timing enumeration).
_DUMMY_HASH = _hasher.hash("stayvalid-timing-equalization-dummy")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, password)
    except (VerificationError, InvalidHashError):
        return False


def verify_dummy(password: str) -> None:
    """Burn one Argon2 verification; result is intentionally discarded."""
    verify_password(password, _DUMMY_HASH)


def create_access_token(user_id: int, token_version: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "typ": "access",
        "tv": token_version,
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_ttl_minutes),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


# Backwards-compatible alias for older imports/tests.
def create_token(user_id: int, token_version: int = 0) -> str:
    return create_access_token(user_id, token_version)


def decode_access_token(token: str) -> dict | None:
    """Return verified claims, or None for any invalid token.

    The algorithm is pinned (no alg-confusion), expiry is enforced by
    PyJWT, and only typ=access tokens are accepted here — a refresh
    token can never be replayed as an access token.
    """
    try:
        payload = jwt.decode(
            token, settings.secret_key, algorithms=[settings.algorithm]
        )
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != "access":
        return None
    return payload


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
