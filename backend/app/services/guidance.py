"""Generic renewal guidance per document type.

Deliberately general and factual: where to go and what to ask, never
case-specific immigration advice. Every entry carries the disclaimer.
"""

DISCLAIMER = (
    "General information only — not legal or immigration advice. "
    "Confirm your specific situation with your school's DSO "
    "(Designated School Official) or an immigration attorney."
)

GUIDANCE: dict[str, dict] = {
    "passport": {
        "title": "Passport",
        "summary": "Renew through your home country's embassy or consulate.",
        "steps": [
            "Check your consulate's passport renewal page for required forms and fees.",
            "Many consulates require an in-person appointment — book early; processing can take weeks to months.",
            "Keep your F-1 status documents (I-20) with you when you travel to the consulate.",
            "After renewal, tell your DSO and update any school records that list your passport expiry.",
        ],
    },
    "f1_visa": {
        "title": "F-1 Visa",
        "summary": (
            "A visa stamp is an entry document. Many students remain in "
            "valid F-1 status inside the US even after the visa stamp "
            "expires — ask your DSO before assuming you must renew."
        ),
        "steps": [
            "Talk to your DSO before planning travel if your visa stamp has expired.",
            "Visa renewal generally happens at a US embassy/consulate outside the US.",
            "You will typically need a valid I-20 with a current travel signature to re-enter.",
        ],
    },
    "i20_program_end": {
        "title": "I-20 Program End Date",
        "summary": (
            "If you need more time to finish your program, ask your DSO "
            "about a program extension well before this date."
        ),
        "steps": [
            "Meet your academic advisor to confirm your expected completion term.",
            "Ask your DSO about extension eligibility and required documentation.",
            "Extensions generally must be requested before the program end date — do not wait.",
            "If you are finishing early or changing levels, ask your DSO what changes.",
        ],
    },
    "ead_card": {
        "title": "EAD Card (Work Authorization)",
        "summary": (
            "EAD renewal rules depend on the category (e.g. OPT vs STEM "
            "OPT). Start the conversation with your DSO early."
        ),
        "steps": [
            "Confirm your EAD category and whether renewal/extension applies to you.",
            "Ask your DSO about filing windows — some applications cannot be filed too early or too late.",
            "Do not work beyond your authorized dates while a renewal is pending unless your DSO confirms you may.",
        ],
    },
    "drivers_license": {
        "title": "Driver's License / State ID",
        "summary": "Renew at your state DMV; bring your immigration documents.",
        "steps": [
            "Check your state DMV's renewal requirements for F-1 students.",
            "Bring passport, I-20, and proof of address as your state requires.",
            "Some states tie license validity to your authorized stay — ask the DMV if unsure.",
        ],
    },
    "travel_signature": {
        "title": "I-20 Travel Signature",
        "summary": (
            "Travel endorsements are generally valid 12 months "
            "(6 months on post-completion OPT). Get a fresh one before "
            "international travel."
        ),
        "steps": [
            "Request a travel signature from your DSO/international office before booking travel.",
            "Check the signature date on page 2 of your I-20 before you leave the US.",
            "Carry your signed I-20, passport, and visa when re-entering.",
        ],
    },
    "custom": {
        "title": "Custom Document",
        "summary": "Track any other date that matters to your status or life.",
        "steps": [
            "Note where renewal happens in the notes field (never write document numbers).",
            "Set reminders early enough to act, not just to worry.",
        ],
    },
}


def guidance_for(document_type: str) -> dict:
    entry = GUIDANCE.get(document_type, GUIDANCE["custom"])
    return {**entry, "type": document_type, "disclaimer": DISCLAIMER}
