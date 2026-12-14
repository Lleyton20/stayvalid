"""POST /agent/chat — guarded, tool-grounded answers (Phase A step 2).

Authenticated, rate-limited per user, and messages are never persisted.
Guardrails (document-number refusal, DSO escalation) run in code before
the planner; see services/agent_chat.py.
"""

from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import current_user
from ..models import User
from ..ratelimit import limiter
from ..services.agent_chat import answer_chat
from ..services.agent_tools import ToolContext

router = APIRouter(tags=["agent"])


class ChatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=1000)


class ChatOut(BaseModel):
    reply: str
    tools_used: list[str]
    guardrail: str | None
    disclaimer: str


@router.post("/agent/chat", response_model=ChatOut)
def chat(
    body: ChatIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> ChatOut:
    # Agent calls are the expensive/abusable surface once an LLM planner
    # lands; cap per user now so the limit is already in place.
    limiter.check(f"agent-chat:{user.id}", limit=60, window_seconds=3600)
    result = answer_chat(
        ToolContext(db=db, user=user, today=date.today()), body.message
    )
    return ChatOut(
        reply=result.reply,
        tools_used=result.tools_used,
        guardrail=result.guardrail,
        disclaimer=result.disclaimer,
    )
