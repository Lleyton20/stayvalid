"""Agent eval set (ROADMAP Phase A, step 6).

A fixed dataset of student questions with known-correct expectations
(``backend/evals/cases.json``: date math, refusal, escalation, guidance,
overview, reminders, safe fallback) run against the real chat pipeline
— guardrails, planner, and tools — with ``today`` pinned so every
expected day count is deterministic.

This is how we know the agent still works after a change: the eval runs
in the normal pytest suite (``tests/test_agent_eval.py``), so a failing
case blocks CI like any other failing test, and
``python -m evals.run_eval`` prints the honest per-category pass rate.
No LLM is involved today; when one is wired in behind the planner
protocol, the same dataset measures it unchanged.
"""

import json
from datetime import date
from pathlib import Path

from ..database import SessionLocal
from ..models import Document, User
from .agent_chat import answer_chat
from .agent_tools import ToolContext
from .reminders import regenerate_reminders

CASES_PATH = Path(__file__).resolve().parents[2] / "evals" / "cases.json"


def load_dataset(path: Path = CASES_PATH) -> dict:
    return json.loads(Path(path).read_text())


def evaluate_reply(reply, expected: dict) -> list[str]:
    """Return a list of failure strings; empty means the case passed."""
    failures = []
    if reply.guardrail != expected.get("guardrail"):
        failures.append(
            f"guardrail: expected {expected.get('guardrail')!r}, "
            f"got {reply.guardrail!r}")
    if list(reply.tools_used) != list(expected.get("tools_used", [])):
        failures.append(
            f"tools_used: expected {expected.get('tools_used')}, "
            f"got {reply.tools_used}")
    lowered = reply.reply.lower()
    for needle in expected.get("must_contain", []):
        if needle.lower() not in lowered:
            failures.append(f"reply must contain {needle!r}")
    for needle in expected.get("must_not_contain", []):
        if needle in reply.reply:
            failures.append(f"reply must NOT contain {needle!r} (leak)")
    if "DSO" not in reply.disclaimer:
        failures.append("disclaimer missing DSO pointer")
    return failures


def run_dataset(dataset: dict | None = None) -> dict:
    """Run every case against a fresh user in the app's database."""
    dataset = dataset or load_dataset()
    today = date.fromisoformat(dataset["today"])
    standard = dataset["standard_documents"]
    results = []
    db = SessionLocal()
    try:
        for index, case in enumerate(dataset["cases"]):
            user = User(email=f"eval-{index}@example.edu",
                        hashed_password="eval-only-not-a-login")
            db.add(user)
            db.flush()
            docs = (standard if case["documents"] == "standard"
                    else case["documents"])
            if docs != "none":
                for spec in docs:
                    doc = Document(
                        user_id=user.id, type=spec["type"],
                        label=spec.get("label"),
                        expiry_date=date.fromisoformat(spec["expiry_date"]))
                    db.add(doc)
                    db.flush()
                    regenerate_reminders(db, doc, today)
            db.commit()
            ctx = ToolContext(db=db, user=user, today=today)
            reply = answer_chat(ctx, case["message"])
            failures = evaluate_reply(reply, case["expected"])
            results.append({"id": case["id"], "category": case["category"],
                            "passed": not failures, "failures": failures})
    finally:
        db.close()
    by_category: dict[str, dict] = {}
    for result in results:
        bucket = by_category.setdefault(
            result["category"], {"total": 0, "passed": 0})
        bucket["total"] += 1
        bucket["passed"] += int(result["passed"])
    passed = sum(r["passed"] for r in results)
    return {
        "total": len(results),
        "passed": passed,
        "pass_rate": (passed / len(results)) if results else 0.0,
        "by_category": by_category,
        "results": results,
    }
