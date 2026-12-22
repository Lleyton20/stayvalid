"""Time-based one-time passwords (TOTP, RFC 6238) built on HOTP (RFC 4226).

Implemented from the standard library only (hmac/hashlib/base64) so the
algorithm is readable end to end: a shared secret and the current
30-second time step go into HMAC-SHA1, the digest is dynamically
truncated, and the result is taken modulo 10**digits.

Verification accepts the neighbouring steps (±1 step, i.e. ±30 seconds)
to tolerate clock drift between the server and the student's
authenticator app, and returns the step that matched so the caller can
enforce replay protection: a step that has already been consumed must
never verify again, so the same code can never be spent twice.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

DIGITS = 6
PERIOD_SECONDS = 30
WINDOW_STEPS = 1  # accept one step either side for clock drift


def new_totp_secret() -> str:
    """A fresh 160-bit secret, base32-encoded the way authenticator apps expect."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _hotp(secret_b32: str, counter: int, digits: int = DIGITS) -> str:
    padding = "=" * (-len(secret_b32) % 8)
    key = base64.b32decode(secret_b32.upper() + padding)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(binary % (10**digits)).zfill(digits)


def totp_at(
    secret_b32: str,
    timestamp: float,
    digits: int = DIGITS,
    period: int = PERIOD_SECONDS,
) -> str:
    return _hotp(secret_b32, int(timestamp // period), digits=digits)


def current_step(timestamp: float | None = None, period: int = PERIOD_SECONDS) -> int:
    ts = time.time() if timestamp is None else timestamp
    return int(ts // period)


def verify_totp(
    secret_b32: str,
    code: str,
    *,
    timestamp: float | None = None,
    last_used_step: int | None = None,
    digits: int = DIGITS,
    period: int = PERIOD_SECONDS,
) -> int | None:
    """Return the matched time step if `code` is valid, else None.

    A code only matches a step strictly newer than `last_used_step`, so
    replaying the same code inside its validity window fails.
    """
    if not code or not code.isdigit() or len(code) != digits:
        return None
    step_now = current_step(timestamp, period)
    for step in range(step_now + WINDOW_STEPS, step_now - WINDOW_STEPS - 1, -1):
        if last_used_step is not None and step <= last_used_step:
            continue
        expected = _hotp(secret_b32, step, digits=digits)
        if hmac.compare_digest(expected, code):
            return step
    return None


def provisioning_uri(secret_b32: str, account_email: str, issuer: str = "StayValid") -> str:
    """The otpauth:// URI authenticator apps scan as a QR code."""
    label = quote(f"{issuer}:{account_email}", safe=":")
    return (
        f"otpauth://totp/{label}?secret={secret_b32}"
        f"&issuer={quote(issuer)}&digits={DIGITS}&period={PERIOD_SECONDS}"
    )
