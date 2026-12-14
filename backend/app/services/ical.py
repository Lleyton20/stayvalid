"""iCalendar (.ics) export: expiry events + reminder events.

Hand-rolled RFC 5545 subset: all-day VEVENTs, CRLF line endings,
escaped text. No external dependency for ~60 lines of format.
"""

from datetime import date, datetime, timedelta, timezone

from ..models import Document
from .reminders import schedule_for


def _escape(text: str) -> str:
    # Strip CR and other control characters first: a label containing
    # CRLF must never be able to inject extra calendar events.
    text = "".join(ch for ch in text if ch == "\n" or ord(ch) >= 0x20)
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _event(uid: str, day: date, summary: str, description: str, stamp: str) -> list[str]:
    return [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{stamp}",
        f"DTSTART;VALUE=DATE:{day.strftime('%Y%m%d')}",
        f"DTEND;VALUE=DATE:{(day + timedelta(days=1)).strftime('%Y%m%d')}",
        f"SUMMARY:{_escape(summary)}",
        f"DESCRIPTION:{_escape(description)}",
        "END:VEVENT",
    ]


def build_ics(documents: list[Document], offsets: list[int]) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//StayValid//Document Dates//EN",
        "CALSCALE:GREGORIAN",
    ]
    for doc in documents:
        label = doc.label or doc.type.replace("_", " ").title()
        lines += _event(
            uid=f"stayvalid-doc-{doc.id}-expiry@stayvalid",
            day=doc.expiry_date,
            summary=f"{label} expires",
            description=(
                f"{label} expiry date tracked in StayValid. "
                "Confirm next steps with your DSO."
            ),
            stamp=stamp,
        )
        for offset, remind_on in schedule_for(doc.expiry_date, offsets):
            lines += _event(
                uid=f"stayvalid-doc-{doc.id}-reminder-{offset}@stayvalid",
                day=remind_on,
                summary=f"Reminder: {label} expires in {offset} day(s)",
                description=(
                    f"{label} expires on {doc.expiry_date.isoformat()}. "
                    "Open StayValid for renewal guidance."
                ),
                stamp=stamp,
            )
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
