"""WhatsApp reminder delivery via the Meta WhatsApp Cloud API.

Phase B step 5 (design + interface). The full design — Twilio vs Meta
Cloud API, opt-in flow, template rules, costs, and the account steps
only the project owner can complete — lives in ``docs/WHATSAPP.md``.

What is real here today:

- :class:`WhatsAppNotifier` builds genuine Cloud API payloads for
  proactive reminders: a *template message*, because WhatsApp only
  allows business-initiated messages outside the 24-hour customer
  service window as pre-approved templates. Free-form text is offered
  only through :meth:`WhatsAppNotifier.send_text`, documented as
  valid solely inside that window.
- Delivery goes through an injectable ``transport`` callable so tests
  drive the full payload/retry path with no network and no real
  credentials. The default transport POSTs JSON to the Graph API with
  the access token in the ``Authorization`` header — the token never
  appears in a payload, a log line, or an exception message.
- Transient failures are retried with exponential backoff, mirroring
  :class:`~app.services.notifier.EmailNotifier`; after the last
  attempt the error is re-raised so a caller can leave the reminder
  undelivered instead of marking it sent.

What is deliberately NOT here yet: no phone number is stored on the
user model, there is no opt-in/consent flow, and WhatsApp is not a
selectable ``reminder_channel``. A WhatsApp number is sensitive
personal data; per the design doc it is only collected with explicit
consent once the Meta business account, number, and message template
are approved — account steps only the project owner can complete.
Nothing in this module fakes a send.
"""

import json
import logging
import re
import time
import urllib.error
import urllib.request
from typing import Callable

logger = logging.getLogger("stayvalid.whatsapp")

GRAPH_API_BASE = "https://graph.facebook.com/v21.0"

# E.164 shape: optional leading +, then 7–15 digits, first non-zero.
# This validates format only — it never proves a number is real,
# reachable, or consented to.
_PHONE_RE = re.compile(r"^\+?[1-9]\d{6,14}$")

# Template names are lowercase letters, digits, and underscores
# (Meta's naming rule for message templates).
_TEMPLATE_RE = re.compile(r"^[a-z0-9_]+$")


class WhatsAppError(RuntimeError):
    """A WhatsApp delivery failed (after retries, where they apply)."""


def _validate_phone(to_phone: str) -> str:
    """Return the digits-only form Meta expects, or raise."""
    if not isinstance(to_phone, str) or not _PHONE_RE.match(to_phone.strip()):
        raise ValueError(
            "WhatsApp recipient must be a phone number in international "
            "format (7–15 digits, optional leading +)."
        )
    return to_phone.strip().lstrip("+")


def _validate_template(template_name: str) -> str:
    if not isinstance(template_name, str) or not _TEMPLATE_RE.match(
        template_name.strip()
    ):
        raise ValueError(
            "Template name must be lowercase letters, digits, and "
            "underscores — the name of a template approved in the "
            "Meta business account."
        )
    return template_name.strip()


def _graph_transport(*, phone_number_id: str, access_token: str) -> Callable[[dict], None]:
    """Default transport: POST the payload to the Cloud API.

    Raises :class:`WhatsAppError` on any HTTP or network failure. The
    response body is never included in the error — it can echo back
    recipient data, and errors end up in logs.
    """
    url = f"{GRAPH_API_BASE}/{phone_number_id}/messages"

    def send(payload: dict) -> None:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                response.read()
        except (urllib.error.URLError, OSError) as exc:
            raise WhatsAppError(
                f"WhatsApp Cloud API request failed ({type(exc).__name__})"
            ) from exc

    return send


class WhatsAppNotifier:
    """Sends StayValid reminders through the WhatsApp Cloud API.

    ``transport`` and ``sleep`` are injectable so tests can drive the
    full retry path without a network or a real clock, exactly like
    the email notifier's SMTP factory seam.
    """

    def __init__(
        self,
        *,
        phone_number_id: str,
        access_token: str,
        transport: Callable[[dict], None] | None = None,
        max_attempts: int = 3,
        retry_base_seconds: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not phone_number_id:
            raise ValueError("WhatsAppNotifier requires a phone number ID")
        if not access_token:
            raise ValueError("WhatsAppNotifier requires an access token")
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._phone_number_id = phone_number_id
        self._max_attempts = max_attempts
        self._retry_base = retry_base_seconds
        self._sleep = sleep
        self._transport = transport or _graph_transport(
            phone_number_id=phone_number_id, access_token=access_token
        )

    def _deliver(self, payload: dict) -> None:
        last_error: Exception | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                self._transport(payload)
                # Count only — never log the recipient or the payload.
                logger.info(
                    "reminder dispatched via whatsapp notifier (attempt %d)",
                    attempt,
                )
                return
            except Exception as exc:  # transport-defined failure
                last_error = exc
                logger.warning(
                    "whatsapp reminder attempt %d of %d failed (%s)",
                    attempt,
                    self._max_attempts,
                    type(exc).__name__,
                )
                if attempt < self._max_attempts:
                    self._sleep(self._retry_base * (2 ** (attempt - 1)))
        assert last_error is not None  # max_attempts >= 1
        raise last_error

    def send_template(
        self,
        *,
        to_phone: str,
        template_name: str,
        body_parameters: list[str] | tuple[str, ...] = (),
        language_code: str = "en_US",
    ) -> None:
        """Send a proactive reminder as an approved template message.

        This is the only shape a business-initiated reminder may take
        outside the 24-hour customer service window. ``body_parameters``
        fill the template's ``{{1}}``, ``{{2}}``, … placeholders in
        order — for StayValid that means a document label and a date,
        never a document number (dates, not documents).
        """
        recipient = _validate_phone(to_phone)
        template = _validate_template(template_name)
        parameters = [
            {"type": "text", "text": str(value)} for value in body_parameters
        ]
        template_payload: dict = {"name": template, "language": {"code": language_code}}
        if parameters:
            template_payload["components"] = [
                {"type": "body", "parameters": parameters}
            ]
        self._deliver(
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": recipient,
                "type": "template",
                "template": template_payload,
            }
        )

    def send_text(self, *, to_phone: str, body: str) -> None:
        """Send a free-form text — valid ONLY inside the 24-hour window.

        WhatsApp rejects business-initiated free-form messages outside
        the customer service window that opens when the student last
        messages the StayValid number. Reminder delivery must use
        :meth:`send_template`; this exists for replies within an open
        conversation.
        """
        recipient = _validate_phone(to_phone)
        if not body or not body.strip():
            raise ValueError("WhatsApp text body must not be empty")
        self._deliver(
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": recipient,
                "type": "text",
                "text": {"preview_url": False, "body": body},
            }
        )


def get_whatsapp_notifier(settings=None) -> WhatsAppNotifier:
    """Build a WhatsAppNotifier from configuration, failing fast.

    Requires ``STAYVALID_WHATSAPP_PHONE_NUMBER_ID`` and
    ``STAYVALID_WHATSAPP_ACCESS_TOKEN``. Missing settings raise a
    clear error — this never falls back to pretending a message was
    sent. Deliberately separate from ``get_notifier``: WhatsApp is
    not a selectable reminder channel until the opt-in flow in
    ``docs/WHATSAPP.md`` is built.
    """
    if settings is None:
        from ..config import settings as settings  # local import: cycle-safe

    if not settings.whatsapp_phone_number_id or not settings.whatsapp_access_token:
        raise RuntimeError(
            "WhatsApp delivery requires STAYVALID_WHATSAPP_PHONE_NUMBER_ID "
            "and STAYVALID_WHATSAPP_ACCESS_TOKEN to be set (see "
            "docs/WHATSAPP.md for the account setup steps)."
        )
    return WhatsAppNotifier(
        phone_number_id=settings.whatsapp_phone_number_id,
        access_token=settings.whatsapp_access_token,
        max_attempts=settings.whatsapp_max_attempts,
    )
