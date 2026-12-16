"""Pluggable reminder delivery.

The outbox pattern: reminders are rows first, delivery second. The
console notifier is the local/demo default; ``EmailNotifier`` sends
real mail over SMTP when credentials are configured through the
environment. Nothing here fakes a send — a reminder is only marked
sent after notify() returns without raising, and the email notifier
retries transient failures with backoff before giving up.
"""

import logging
import smtplib
import time
from email.message import EmailMessage
from typing import Callable, Protocol

logger = logging.getLogger("stayvalid.notifier")


class Notifier(Protocol):
    def notify(self, *, to_email: str, subject: str, body: str) -> None:
        ...


class ConsoleNotifier:
    """Logs reminders. The honest default for local/demo use."""

    def notify(self, *, to_email: str, subject: str, body: str) -> None:
        # Log that a reminder fired, never who it was for or its
        # contents — logs get copied to places the database never goes.
        logger.info("reminder dispatched via console notifier")
        print(f"[StayValid reminder] {subject}")


class EmailNotifier:
    """Sends reminders over SMTP (stdlib ``smtplib``).

    Credentials and server settings come from the caller (built from
    environment-backed ``Settings`` by :func:`get_notifier`); nothing
    is read from the repo. Transient failures (connection errors and
    SMTP errors) are retried with exponential backoff; after the last
    attempt the error is re-raised so the outbox worker leaves the
    reminder ``due`` for the next run instead of marking it sent.

    ``smtp_factory`` and ``sleep`` are injectable so tests can drive
    the full retry path without a network or a real clock.
    """

    def __init__(
        self,
        *,
        host: str,
        port: int = 587,
        username: str = "",
        password: str = "",
        from_email: str,
        use_starttls: bool = True,
        timeout_seconds: float = 10.0,
        max_attempts: int = 3,
        retry_base_seconds: float = 0.5,
        smtp_factory: Callable[..., smtplib.SMTP] = smtplib.SMTP,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not host:
            raise ValueError("EmailNotifier requires an SMTP host")
        if not from_email:
            raise ValueError("EmailNotifier requires a from address")
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._from_email = from_email
        self._use_starttls = use_starttls
        self._timeout = timeout_seconds
        self._max_attempts = max_attempts
        self._retry_base = retry_base_seconds
        self._smtp_factory = smtp_factory
        self._sleep = sleep

    def _send_once(self, *, to_email: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = self._from_email
        message["To"] = to_email
        message["Subject"] = subject
        message.set_content(body)
        with self._smtp_factory(
            self._host, self._port, timeout=self._timeout
        ) as server:
            if self._use_starttls:
                server.starttls()
            if self._username:
                server.login(self._username, self._password)
            server.send_message(message)

    def notify(self, *, to_email: str, subject: str, body: str) -> None:
        last_error: Exception | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                self._send_once(to_email=to_email, subject=subject, body=body)
                # Count only — never log the recipient or the body.
                logger.info(
                    "reminder dispatched via email notifier (attempt %d)",
                    attempt,
                )
                return
            except (OSError, smtplib.SMTPException) as exc:
                last_error = exc
                logger.warning(
                    "email reminder attempt %d of %d failed (%s)",
                    attempt,
                    self._max_attempts,
                    type(exc).__name__,
                )
                if attempt < self._max_attempts:
                    self._sleep(self._retry_base * (2 ** (attempt - 1)))
        assert last_error is not None  # max_attempts >= 1
        raise last_error


class WebhookNotifier:
    """Interface stub for POSTing reminders to a user webhook."""

    def notify(self, *, to_email: str, subject: str, body: str) -> None:
        raise NotImplementedError(
            "WebhookNotifier is not configured; implement notify() "
            "to POST the reminder payload to the user's webhook URL."
        )


def get_notifier(settings=None) -> Notifier:
    """Build the notifier selected by configuration.

    ``STAYVALID_NOTIFIER=console`` (default) keeps local/demo behavior.
    ``email`` requires SMTP host + from address and fails fast with a
    clear error when they are missing — it never falls back to
    pretending an email was sent.
    """
    if settings is None:
        from ..config import settings as settings  # local import: cycle-safe

    kind = (settings.notifier or "console").strip().lower()
    if kind == "console":
        return ConsoleNotifier()
    if kind == "email":
        if not settings.smtp_host or not settings.smtp_from:
            raise RuntimeError(
                "STAYVALID_NOTIFIER=email requires STAYVALID_SMTP_HOST "
                "and STAYVALID_SMTP_FROM to be set."
            )
        return EmailNotifier(
            host=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_username,
            password=settings.smtp_password,
            from_email=settings.smtp_from,
            use_starttls=settings.smtp_use_starttls,
            max_attempts=settings.email_max_attempts,
        )
    raise RuntimeError(f"Unknown STAYVALID_NOTIFIER value: {kind!r}")
