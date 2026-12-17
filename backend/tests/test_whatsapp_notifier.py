"""WhatsAppNotifier + config factory (Phase B step 5).

The transport is faked at the callable seam — no network, no real
Meta credentials, no real phone numbers (555-range fixtures only).
These tests prove payload shape, validation, and retry behavior;
they do NOT prove a live send, which needs the Meta account steps in
docs/WHATSAPP.md.
"""

from dataclasses import dataclass

import pytest

from app.services.whatsapp import WhatsAppError, WhatsAppNotifier, get_whatsapp_notifier

PHONE = "+1 555 010 2030".replace(" ", "")  # +15550102030, fictional range


class FakeTransport:
    """Records payloads; can be told to fail the first N attempts."""

    def __init__(self, failures_left=0):
        self.payloads = []
        self.failures_left = failures_left

    def __call__(self, payload):
        if self.failures_left > 0:
            self.failures_left -= 1
            raise WhatsAppError("provider unavailable")
        self.payloads.append(payload)


def _notifier(transport, **overrides):
    kwargs = dict(
        phone_number_id="1234567890",
        access_token="test-token",
        transport=transport,
        sleep=lambda _s: None,
    )
    kwargs.update(overrides)
    return WhatsAppNotifier(**kwargs)


def test_template_payload_matches_cloud_api_shape():
    transport = FakeTransport()
    _notifier(transport).send_template(
        to_phone=PHONE,
        template_name="stayvalid_expiry_reminder",
        body_parameters=["Passport", "2027-03-01"],
    )
    assert len(transport.payloads) == 1
    payload = transport.payloads[0]
    assert payload["messaging_product"] == "whatsapp"
    assert payload["to"] == "15550102030"  # digits only, + stripped
    assert payload["type"] == "template"
    template = payload["template"]
    assert template["name"] == "stayvalid_expiry_reminder"
    assert template["language"] == {"code": "en_US"}
    assert template["components"] == [
        {
            "type": "body",
            "parameters": [
                {"type": "text", "text": "Passport"},
                {"type": "text", "text": "2027-03-01"},
            ],
        }
    ]


def test_template_without_parameters_has_no_components():
    transport = FakeTransport()
    _notifier(transport).send_template(
        to_phone=PHONE, template_name="stayvalid_generic_reminder"
    )
    assert "components" not in transport.payloads[0]["template"]


def test_text_payload_shape():
    transport = FakeTransport()
    _notifier(transport).send_text(to_phone=PHONE, body="Your dates are on track.")
    payload = transport.payloads[0]
    assert payload["type"] == "text"
    assert payload["text"] == {"preview_url": False, "body": "Your dates are on track."}


def test_retries_then_succeeds_with_backoff():
    transport = FakeTransport(failures_left=2)
    sleeps = []
    _notifier(transport, sleep=sleeps.append).send_template(
        to_phone=PHONE, template_name="stayvalid_expiry_reminder"
    )
    assert len(transport.payloads) == 1
    assert sleeps == [0.5, 1.0]  # exponential backoff


def test_raises_after_retries_exhausted():
    transport = FakeTransport(failures_left=99)
    with pytest.raises(WhatsAppError):
        _notifier(transport, max_attempts=2).send_text(to_phone=PHONE, body="hi")
    assert transport.payloads == []  # nothing was ever accepted


@pytest.mark.parametrize(
    "bad_phone",
    ["", "555-0102", "not-a-number", "+0123456789", "1234567890123456", None],
)
def test_invalid_phone_rejected_before_any_send(bad_phone):
    transport = FakeTransport()
    with pytest.raises(ValueError):
        _notifier(transport).send_template(
            to_phone=bad_phone, template_name="stayvalid_expiry_reminder"
        )
    assert transport.payloads == []


@pytest.mark.parametrize(
    "bad_template", ["", "Has Spaces", "UPPERCASE", "with-dashes", None]
)
def test_invalid_template_name_rejected(bad_template):
    transport = FakeTransport()
    with pytest.raises(ValueError):
        _notifier(transport).send_template(to_phone=PHONE, template_name=bad_template)
    assert transport.payloads == []


def test_empty_text_body_rejected():
    with pytest.raises(ValueError):
        _notifier(FakeTransport()).send_text(to_phone=PHONE, body="  ")


def test_constructor_requires_credentials():
    with pytest.raises(ValueError):
        WhatsAppNotifier(phone_number_id="", access_token="t", transport=FakeTransport())
    with pytest.raises(ValueError):
        WhatsAppNotifier(phone_number_id="1", access_token="", transport=FakeTransport())
    with pytest.raises(ValueError):
        _notifier(FakeTransport(), max_attempts=0)


@dataclass
class FakeSettings:
    whatsapp_phone_number_id: str = ""
    whatsapp_access_token: str = ""
    whatsapp_max_attempts: int = 3


def test_factory_fails_fast_without_credentials():
    with pytest.raises(RuntimeError):
        get_whatsapp_notifier(FakeSettings())
    with pytest.raises(RuntimeError):
        get_whatsapp_notifier(FakeSettings(whatsapp_phone_number_id="123"))


def test_factory_builds_notifier_with_credentials():
    notifier = get_whatsapp_notifier(
        FakeSettings(
            whatsapp_phone_number_id="1234567890",
            whatsapp_access_token="test-token",
        )
    )
    assert isinstance(notifier, WhatsAppNotifier)
