"""Agent tool API (ROADMAP Phase A, step 1).

Typed tools over the existing services, built *before* any LLM is wired
in. The contract this module enforces is the product's core agent rule:

    Deterministic code does the math; the LLM only explains.

Every day count, status, and reminder date returned here is computed by
``services/status.py`` / ``services/reminders.py`` from the student's
stored dates. A future chat layer may *call* these tools and phrase the
results in plain English, but it never computes a deadline itself and
never sees a document number — no such field exists to return.

Tool arguments are treated as untrusted input (they will one day come
from a model): unknown tools, unknown arguments, wrong types, invalid
document types, and malformed dates are all rejected with ``ToolError``
instead of being guessed at. The one write tool,
``add_document_date``, additionally requires explicit confirmation, so a
chat layer cannot silently change a student's dates.
"""

import re
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Document, DocumentType, Reminder, ReminderStatus, User
from .guidance import guidance_for
from .reminders import regenerate_reminders
from .status import compute_status, days_remaining

MAX_DOCUMENTS_PER_USER = 100
MIN_YEAR, MAX_YEAR = 2000, 2100
_LONG_DIGITS = re.compile(r"\d{7,}")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_DOCUMENT_TYPES = [t.value for t in DocumentType]


class ToolError(ValueError):
    """A tool call was invalid or not permitted. Safe to show the caller."""


@dataclass(frozen=True)
class ToolContext:
    """Who the tools act for, and what 'today' means for date math.

    ``today`` is injected (never read from the clock inside a tool) so
    tests and the future eval set can pin exact dates.
    """

    db: Session
    user: User
    today: date


# JSON-schema-style specs a chat layer can hand to a model verbatim.
# ``read_only`` / ``requires_confirmation`` are StayValid metadata: the
# dispatcher enforces them regardless of what the caller claims.
TOOL_SPECS: list[dict] = [
    {
        "name": "get_documents",
        "description": (
            "List the student's tracked document types and expiry dates, "
            "sorted by urgency, with computed status and days remaining. "
            "Optionally filter to one document type."
        ),
        "read_only": True,
        "requires_confirmation": False,
        "parameters": {
            "type": "object",
            "properties": {
                "document_type": {"type": "string", "enum": _DOCUMENT_TYPES},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "days_until_expiry",
        "description": (
            "Exact days until expiry and status for one document (by id) "
            "or every document of a type, computed in code. Pass as_of "
            "(YYYY-MM-DD) to answer 'will this still be valid on that "
            "date?' — e.g. a planned travel date."
        ),
        "read_only": True,
        "requires_confirmation": False,
        "parameters": {
            "type": "object",
            "properties": {
                "document_id": {"type": "integer"},
                "document_type": {"type": "string", "enum": _DOCUMENT_TYPES},
                "as_of": {"type": "string", "format": "date"},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_reminder_schedule",
        "description": (
            "The student's scheduled reminders (date, days-before-expiry "
            "offset, status), optionally for one document."
        ),
        "read_only": True,
        "requires_confirmation": False,
        "parameters": {
            "type": "object",
            "properties": {
                "document_id": {"type": "integer"},
                "include_sent": {"type": "boolean"},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_renewal_guidance",
        "description": (
            "Generic renewal guidance for a document type, including the "
            "DSO disclaimer. General information, never case-specific "
            "immigration advice."
        ),
        "read_only": True,
        "requires_confirmation": False,
        "parameters": {
            "type": "object",
            "properties": {
                "document_type": {"type": "string", "enum": _DOCUMENT_TYPES},
            },
            "required": ["document_type"],
            "additionalProperties": False,
        },
    },
    {
        "name": "add_document_date",
        "description": (
            "Track a new expiry date (type + date only — never a document "
            "number) and generate its reminders. Requires the student to "
            "confirm before it runs."
        ),
        "read_only": False,
        "requires_confirmation": True,
        "parameters": {
            "type": "object",
            "properties": {
                "document_type": {"type": "string", "enum": _DOCUMENT_TYPES},
                "expiry_date": {"type": "string", "format": "date"},
                "label": {"type": "string", "maxLength": 120},
                "issue_date": {"type": "string", "format": "date"},
            },
            "required": ["document_type", "expiry_date"],
            "additionalProperties": False,
        },
    },
]

_SPECS_BY_NAME = {spec["name"]: spec for spec in TOOL_SPECS}


# --- argument validation (tool calls are untrusted input) -------------


def _check_arguments(spec: dict, arguments: dict) -> None:
    if not isinstance(arguments, dict):
        raise ToolError("Tool arguments must be an object.")
    properties = spec["parameters"]["properties"]
    unknown = sorted(set(arguments) - set(properties))
    if unknown:
        # Also the privacy boundary: a caller trying to pass e.g.
        # "passport_number" is rejected here, never stored.
        raise ToolError(
            f"Unknown argument(s) for {spec['name']}: {', '.join(unknown)}. "
            "StayValid stores dates, not documents."
        )
    missing = [k for k in spec["parameters"]["required"] if k not in arguments]
    if missing:
        raise ToolError(
            f"Missing required argument(s) for {spec['name']}: "
            f"{', '.join(missing)}."
        )


def _document_type(arguments: dict) -> str:
    value = arguments.get("document_type")
    if value not in _DOCUMENT_TYPES:
        raise ToolError(
            f"document_type must be one of: {', '.join(_DOCUMENT_TYPES)}."
        )
    return value


def _optional_document_type(arguments: dict) -> str | None:
    if "document_type" not in arguments:
        return None
    return _document_type(arguments)


def _parse_date(arguments: dict, key: str, *, required: bool = False) -> date | None:
    value = arguments.get(key)
    if value is None:
        if required:
            raise ToolError(f"{key} is required (YYYY-MM-DD).")
        return None
    if not isinstance(value, str):
        raise ToolError(f"{key} must be a YYYY-MM-DD date string.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ToolError(f"{key} must be a valid YYYY-MM-DD date.") from None
    if not (MIN_YEAR <= parsed.year <= MAX_YEAR):
        raise ToolError(f"{key} year must be between {MIN_YEAR} and {MAX_YEAR}.")
    return parsed


def _optional_int(arguments: dict, key: str) -> int | None:
    value = arguments.get(key)
    if value is None:
        return None
    # bool is a subclass of int; a model sending true for an id is a bug.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ToolError(f"{key} must be an integer.")
    return value


def _optional_bool(arguments: dict, key: str, default: bool = False) -> bool:
    value = arguments.get(key, default)
    if not isinstance(value, bool):
        raise ToolError(f"{key} must be true or false.")
    return value


def _clean_label(arguments: dict) -> str:
    value = arguments.get("label", "")
    if not isinstance(value, str) or len(value) > 120:
        raise ToolError("label must be a string of at most 120 characters.")
    if _CONTROL_CHARS.search(value):
        raise ToolError("Control characters are not allowed in label.")
    # Same rule as the HTTP schema: strip separators, then reject long
    # digit runs so a document number can't hide in a label.
    cleaned = re.sub(r"[\s\-.()/]", "", value)
    if _LONG_DIGITS.search(cleaned):
        raise ToolError(
            "Do not enter document numbers. StayValid stores dates, "
            "not documents."
        )
    return value.strip()


# --- shared shaping ----------------------------------------------------


def _owned_documents(ctx: ToolContext) -> list[Document]:
    return list(
        ctx.db.scalars(
            select(Document)
            .where(Document.user_id == ctx.user.id)
            .order_by(Document.expiry_date)
        ).all()
    )


def _owned_document(ctx: ToolContext, document_id: int) -> Document:
    doc = ctx.db.get(Document, document_id)
    if doc is None or doc.user_id != ctx.user.id:
        # Same rule as the HTTP layer: other students' dates are
        # indistinguishable from nonexistent ones.
        raise ToolError("Document not found.")
    return doc


def _document_view(doc: Document, today: date) -> dict:
    upcoming = [
        r.remind_on
        for r in doc.reminders
        if r.status in (ReminderStatus.pending.value, ReminderStatus.due.value)
        and r.remind_on >= today
    ]
    return {
        "document_id": doc.id,
        "document_type": doc.type,
        "label": doc.label,
        "expiry_date": doc.expiry_date.isoformat(),
        "issue_date": doc.issue_date.isoformat() if doc.issue_date else None,
        "status": compute_status(doc.expiry_date, today).value,
        "days_remaining": days_remaining(doc.expiry_date, today),
        "next_reminder_on": min(upcoming).isoformat() if upcoming else None,
    }


# --- tools -------------------------------------------------------------


def get_documents(ctx: ToolContext, arguments: dict) -> dict:
    document_type = _optional_document_type(arguments)
    docs = _owned_documents(ctx)
    if document_type is not None:
        docs = [d for d in docs if d.type == document_type]
    return {
        "today": ctx.today.isoformat(),
        "documents": [_document_view(d, ctx.today) for d in docs],
    }


def days_until_expiry(ctx: ToolContext, arguments: dict) -> dict:
    document_id = _optional_int(arguments, "document_id")
    document_type = _optional_document_type(arguments)
    as_of = _parse_date(arguments, "as_of") or ctx.today
    if (document_id is None) == (document_type is None):
        raise ToolError("Pass exactly one of document_id or document_type.")
    if document_id is not None:
        docs = [_owned_document(ctx, document_id)]
    else:
        docs = [d for d in _owned_documents(ctx) if d.type == document_type]
        if not docs:
            raise ToolError(f"No tracked {document_type} date found.")
    return {
        "as_of": as_of.isoformat(),
        "results": [
            {
                "document_id": d.id,
                "document_type": d.type,
                "label": d.label,
                "expiry_date": d.expiry_date.isoformat(),
                # Computed here, in code — never by the model.
                "days_remaining": days_remaining(d.expiry_date, as_of),
                "status": compute_status(d.expiry_date, as_of).value,
                "valid_on_as_of": d.expiry_date >= as_of,
            }
            for d in docs
        ],
    }


def get_reminder_schedule(ctx: ToolContext, arguments: dict) -> dict:
    document_id = _optional_int(arguments, "document_id")
    include_sent = _optional_bool(arguments, "include_sent")
    query = (
        select(Reminder)
        .where(Reminder.user_id == ctx.user.id)
        .order_by(Reminder.remind_on)
    )
    if document_id is not None:
        _owned_document(ctx, document_id)  # ownership check, 404-style
        query = query.where(Reminder.document_id == document_id)
    if not include_sent:
        query = query.where(
            Reminder.status.in_(
                [ReminderStatus.pending.value, ReminderStatus.due.value]
            )
        )
    labels = {d.id: (d.label or d.type) for d in _owned_documents(ctx)}
    return {
        "today": ctx.today.isoformat(),
        "reminders": [
            {
                "document_id": r.document_id,
                "document_label": labels.get(r.document_id, ""),
                "offset_days": r.offset_days,
                "remind_on": r.remind_on.isoformat(),
                "status": r.status,
            }
            for r in ctx.db.scalars(query).all()
        ],
    }


def get_renewal_guidance(ctx: ToolContext, arguments: dict) -> dict:
    # ctx unused today; guidance is generic. Kept for a uniform signature
    # so per-student context can be added without changing callers.
    return guidance_for(_document_type(arguments))


def add_document_date(ctx: ToolContext, arguments: dict) -> dict:
    document_type = _document_type(arguments)
    expiry = _parse_date(arguments, "expiry_date", required=True)
    issue = _parse_date(arguments, "issue_date")
    label = _clean_label(arguments)
    if issue is not None:
        if issue > ctx.today:
            raise ToolError("issue_date cannot be in the future.")
        if expiry <= issue:
            raise ToolError("expiry_date must be after issue_date.")
    if len(_owned_documents(ctx)) >= MAX_DOCUMENTS_PER_USER:
        raise ToolError("Document limit reached for this account.")
    doc = Document(
        user_id=ctx.user.id,
        type=document_type,
        label=label,
        expiry_date=expiry,
        issue_date=issue,
    )
    ctx.db.add(doc)
    ctx.db.flush()
    regenerate_reminders(ctx.db, doc, ctx.today)
    ctx.db.commit()
    ctx.db.refresh(doc)
    return {"created": _document_view(doc, ctx.today)}


_TOOLS = {
    "get_documents": get_documents,
    "days_until_expiry": days_until_expiry,
    "get_reminder_schedule": get_reminder_schedule,
    "get_renewal_guidance": get_renewal_guidance,
    "add_document_date": add_document_date,
}


def dispatch_tool(
    ctx: ToolContext,
    name: str,
    arguments: dict | None = None,
    *,
    confirmed: bool = False,
) -> dict:
    """Run one tool call after validating it against its spec.

    Write tools refuse to run unless ``confirmed`` is true — the future
    chat layer must show the student what will change and get a yes
    first. Results are plain JSON-serializable dicts.
    """
    spec = _SPECS_BY_NAME.get(name)
    if spec is None:
        raise ToolError(f"Unknown tool: {name}.")
    arguments = arguments or {}
    _check_arguments(spec, arguments)
    if spec["requires_confirmation"] and not confirmed:
        raise ToolError(
            f"{name} changes stored dates and needs the student's "
            "explicit confirmation first."
        )
    return _TOOLS[name](ctx, arguments)
