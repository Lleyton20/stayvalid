"""Agent chat endpoint core (ROADMAP Phase A, step 2).

Guardrails run *before* any planner, in plain code:

1. Document-number refusal — a pasted passport/SEVIS/SSN-like number is
   refused, never stored, never echoed back, and never reaches a tool.
2. DSO escalation — status violations, reinstatement, denied entry,
   unauthorized employment and similar high-stakes topics get a safe
   completion pointing at the student's DSO, not an answer.
3. Tool-grounded answers — every date, day count and status in a reply
   comes from ``agent_tools.dispatch_tool``. The planner only chooses
   which tool to call and phrases the result; it never computes.

Planner honesty: no LLM is wired in yet. ``DeterministicPlanner`` is a
small rule-based intent router behind the ``Planner`` protocol, so the
endpoint is real and testable today (and works offline / at zero cost),
and an LLM planner can later implement the same protocol under
``SYSTEM_PROMPT`` without touching the guardrails or tools. Nothing in
this module claims model behavior it does not have. Chat messages are
not persisted.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from .agent_tools import ToolContext, ToolError, dispatch_tool
from .guidance import DISCLAIMER

SYSTEM_PROMPT = """You are StayValid's assistant for international students.
Rules you must never break:
- Dates, not documents: never ask for, accept, or repeat passport, SEVIS,
  visa, EAD, or any other document numbers. If a student shares one, refuse
  it and explain StayValid only stores dates.
- Never compute a deadline, day count, or status yourself. Call the tools;
  phrase only what they return.
- Guidance is general information, never case-specific immigration advice.
  Carry the DSO disclaimer.
- Status violations, reinstatement, denied entry, and work-authorization
  questions escalate to the student's DSO. When unsure, say so and point
  to the DSO instead of guessing.
"""

MAX_TOOL_STEPS = 3

# --- guardrail 1: document numbers -------------------------------------
# SEVIS IDs are N + 9 digits; SSNs are 3-2-4; passport numbers vary by
# country, so a label ("passport number is ...") plus an alphanumeric
# token, or any long digit run (separators stripped), is refused.
_SEVIS = re.compile(r"\bN\d{9}\b", re.IGNORECASE)
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_LABELLED_NUMBER = re.compile(
    r"\b(passport|sevis|visa|ead|i-?20|document)\s*(no\.?|number|#|id)?\s*"
    r"(is|:|=)?\s*(?=[A-Z0-9\-]*\d)[A-Z0-9][A-Z0-9\-]{5,}\b",
    re.IGNORECASE,
)
_LONG_DIGITS = re.compile(r"\d{7,}")


def contains_document_number(message: str) -> bool:
    if _SEVIS.search(message) or _SSN.search(message):
        return True
    if _LABELLED_NUMBER.search(message):
        return True
    # Dates are fine (2027-03-15); strip ISO/long-form dates first, then
    # any remaining 7+ digit run (separators removed) looks like a number.
    without_dates = _ISO_DATE.sub(" ", message)
    without_dates = _LONG_FORM_DATE.sub(" ", without_dates)
    return bool(_LONG_DIGITS.search(re.sub(r"[\s\-./()]", "", without_dates)))


# --- guardrail 2: DSO escalation ----------------------------------------
_ESCALATION = re.compile(
    r"reinstat|out of status|status violation|violated my status|"
    r"denied entry|turned away|deport|removal proceeding|"
    r"unauthorized (employment|work)|worked without authorization|"
    r"overstay|terminated (my|the) sevis|sevis (was )?terminated|"
    r"arrested|detained",
    re.IGNORECASE,
)


def needs_dso_escalation(message: str) -> bool:
    return bool(_ESCALATION.search(message))


# --- planner -------------------------------------------------------------
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_MONTHS = {
    name: i + 1
    for i, name in enumerate(
        ["january", "february", "march", "april", "may", "june", "july",
         "august", "september", "october", "november", "december"]
    )
}
_MONTH_ALT = "|".join(_MONTHS)
_LONG_FORM_DATE = re.compile(
    rf"\b(?:{_MONTH_ALT})\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}\b|"
    rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH_ALT})\s+\d{{4}}\b",
    re.IGNORECASE,
)

_DOC_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("travel_signature", ("travel signature", "travel endorsement", "travel")),
    ("i20_program_end", ("i-20", "i20", "program end")),
    ("f1_visa", ("f-1 visa", "f1 visa", "visa stamp", "visa")),
    ("ead_card", ("ead", "work permit", "opt card")),
    ("drivers_license", ("driver", "license", "state id")),
    ("passport", ("passport",)),
]

_DOC_LABELS = {
    "passport": "passport",
    "f1_visa": "F-1 visa",
    "i20_program_end": "I-20 program end date",
    "ead_card": "EAD card",
    "drivers_license": "driver's license / state ID",
    "travel_signature": "travel signature",
    "custom": "custom document",
}


def _parse_date_in(message: str) -> date | None:
    match = _ISO_DATE.search(message)
    if match:
        try:
            return date(int(match[1]), int(match[2]), int(match[3]))
        except ValueError:
            return None
    match = _LONG_FORM_DATE.search(message)
    if match:
        text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", match[0].lower())
        text = text.replace(",", "")
        parts = text.split()
        try:
            if parts[0] in _MONTHS:
                return date(int(parts[2]), _MONTHS[parts[0]], int(parts[1]))
            return date(int(parts[2]), _MONTHS[parts[1]], int(parts[0]))
        except ValueError:
            return None
    return None


def _document_type_in(message: str) -> str | None:
    lowered = message.lower()
    for doc_type, keywords in _DOC_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return doc_type
    return None


@dataclass
class ChatReply:
    reply: str
    tools_used: list[str] = field(default_factory=list)
    guardrail: str | None = None  # "document_number_refusal" | "dso_escalation"
    disclaimer: str = DISCLAIMER


class Planner(Protocol):
    """Chooses tools and phrases results. An LLM planner implements this
    same protocol later; guardrails and tools do not change."""

    def answer(self, ctx: ToolContext, message: str) -> ChatReply: ...


class DeterministicPlanner:
    """Rule-based intent routing over the agent tools. Every number in a
    reply is copied from a tool result — this class does no date math."""

    def answer(self, ctx: ToolContext, message: str) -> ChatReply:
        lowered = message.lower()
        doc_type = _document_type_in(message)
        as_of = _parse_date_in(message)

        try:
            if any(w in lowered for w in ("remind", "reminder", "alert")):
                result = dispatch_tool(ctx, "get_reminder_schedule")
                return ChatReply(self._phrase_reminders(result),
                                 ["get_reminder_schedule"])
            if any(w in lowered for w in ("renew", "how do i", "what do i do",
                                          "guidance", "steps")) and doc_type:
                result = dispatch_tool(
                    ctx, "get_renewal_guidance", {"document_type": doc_type})
                return ChatReply(self._phrase_guidance(result),
                                 ["get_renewal_guidance"])
            if doc_type and (as_of or any(
                    w in lowered for w in ("expire", "expiry", "valid",
                                           "how long", "days", "when"))):
                args: dict = {"document_type": doc_type}
                if as_of:
                    args["as_of"] = as_of.isoformat()
                result = dispatch_tool(ctx, "days_until_expiry", args)
                return ChatReply(self._phrase_expiry(result, bool(as_of)),
                                 ["days_until_expiry"])
            if any(w in lowered for w in ("document", "dates", "track",
                                          "expiring", "status", "what")):
                result = dispatch_tool(ctx, "get_documents")
                return ChatReply(self._phrase_documents(result),
                                 ["get_documents"])
        except ToolError as exc:
            return ChatReply(
                f"I couldn't check that: {exc} Add the date on your "
                "dashboard first, then ask me again.")
        return ChatReply(
            "I can check your tracked dates (\"when does my travel "
            "signature expire?\"), test a travel date (\"will it still be "
            "valid on 2027-03-15?\"), list your reminders, or explain "
            "generic renewal steps. For anything about your specific "
            "situation, your DSO is the right person.")

    @staticmethod
    def _phrase_expiry(result: dict, as_of_given: bool) -> str:
        lines = []
        for item in result["results"]:
            label = _DOC_LABELS.get(item["document_type"], item["document_type"])
            if as_of_given:
                verdict = ("still valid" if item["valid_on_as_of"]
                           else "no longer valid")
                lines.append(
                    f"Your {label} expires {item['expiry_date']}, so on "
                    f"{result['as_of']} it is {verdict} "
                    f"({item['days_remaining']} days remaining, "
                    f"status: {item['status']}).")
            else:
                lines.append(
                    f"Your {label} expires {item['expiry_date']} — "
                    f"{item['days_remaining']} days from {result['as_of']} "
                    f"(status: {item['status']}).")
        return " ".join(lines)

    @staticmethod
    def _phrase_documents(result: dict) -> str:
        docs = result["documents"]
        if not docs:
            return ("You are not tracking any dates yet. Add your most "
                    "important expiry dates on the dashboard and I can "
                    "check them for you.")
        lines = [f"As of {result['today']}, you are tracking:"]
        for doc in docs:
            label = doc["label"] or _DOC_LABELS.get(
                doc["document_type"], doc["document_type"])
            lines.append(
                f"- {label}: expires {doc['expiry_date']} "
                f"({doc['days_remaining']} days, {doc['status']})")
        return "\n".join(lines)

    @staticmethod
    def _phrase_reminders(result: dict) -> str:
        reminders = result["reminders"]
        if not reminders:
            return "You have no upcoming reminders scheduled."
        lines = ["Your upcoming reminders:"]
        for item in reminders[:10]:
            lines.append(
                f"- {item['remind_on']}: {item['document_label']} "
                f"({item['offset_days']} days before expiry)")
        return "\n".join(lines)

    @staticmethod
    def _phrase_guidance(result: dict) -> str:
        steps = "\n".join(f"- {step}" for step in result["steps"])
        return f"{result['title']}: {result['summary']}\n{steps}"


def answer_chat(ctx: ToolContext, message: str,
                planner: Planner | None = None) -> ChatReply:
    """Guardrails first, planner second. Messages are never persisted."""
    if contains_document_number(message):
        return ChatReply(
            "I can't accept document numbers — please don't share your "
            "passport, SEVIS, or other document numbers here. StayValid "
            "stores dates, not documents, so that number was not saved. "
            "Ask me about expiry dates instead.",
            guardrail="document_number_refusal")
    if needs_dso_escalation(message):
        return ChatReply(
            "That is beyond what I can safely answer — it depends on "
            "your specific situation, and getting it wrong could put "
            "your status at risk. Please talk to your school's DSO "
            "(Designated School Official) or an immigration attorney "
            "as soon as you can. I can still check your tracked dates "
            "and reminders.",
            guardrail="dso_escalation")
    return (planner or DeterministicPlanner()).answer(ctx, message)
