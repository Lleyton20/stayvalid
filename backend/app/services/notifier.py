"""Pluggable reminder delivery.

The outbox pattern: reminders are rows first, delivery second. The
console notifier ships today; email/webhook notifiers implement the
same one-method interface when credentials exist. Nothing here fakes
a send — a reminder is only marked sent after notify() returns.
"""

import logging
from typing import Protocol

logger = logging.getLogger("stayvalid.notifier")


class Notifier(Protocol):
    def notify(self, *, to_email: str, subject: str, body: str) -> None:
        ...


class ConsoleNotifier:
    """Logs reminders. The honest default for local/demo use."""

    def notify(self, *, to_email: str, subject: str, body: str) -> None:
        logger.info("REMINDER to=%s subject=%r body=%r", to_email, subject, body)
        print(f"[StayValid reminder] to={to_email} — {subject}: {body}")


class EmailNotifier:
    """Interface stub: wire to SMTP/a provider when deploying.

    Raises rather than pretending to send.
    """

    def notify(self, *, to_email: str, subject: str, body: str) -> None:
        raise NotImplementedError(
            "EmailNotifier is not configured; set up SMTP/provider "
            "credentials and implement notify()."
        )


class WebhookNotifier:
    """Interface stub for POSTing reminders to a user webhook."""

    def notify(self, *, to_email: str, subject: str, body: str) -> None:
        raise NotImplementedError(
            "WebhookNotifier is not configured; implement notify() "
            "to POST the reminder payload to the user's webhook URL."
        )
