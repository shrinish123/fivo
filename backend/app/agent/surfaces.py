"""Settings for each surface that talks to the agent core (design D2.5).

Chat is the only surface on the core so far; voice calls join in phase 5.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import tool_routing
from app.agent.core import Surface, Turn
from app.agent.system_prompt import UserContext, agent_prompt
from app.models.agent_proposal import AgentProposal
from app.services import analytics_service

logger = logging.getLogger(__name__)


async def _chat_prompt(db: AsyncSession, turn: Turn) -> str:
    """The agent prompt, with a THIS MONTH snapshot that answers the
    commonest questions without a tool call. Today is the user's own date:
    in UTC, "today" is still yesterday for someone in India until 5:30 am."""
    from app.services.voice_call_service import local_now  # imports the agent service

    ctx = UserContext(
        first_name=turn.user.first_name,
        preferred_currency=turn.user.preferred_currency,
        today=local_now(turn.user).date(),
    )
    return agent_prompt(
        ctx,
        await _month_snapshot(db, turn.user.id, ctx.today),
        await _drafts_so_far(db, turn.session_id),
    )


def _chat_tools(turn: Turn) -> list[str]:
    """The most-used tools, the groups this message (or the one before it)
    points at; ``search_tools`` finds any other tool mid-turn."""
    previous = next((m["content"] for m in reversed(turn.history[:-1]) if m["role"] == "user"), "")
    return tool_routing.select_tools(turn.text, previous)


CHAT = Surface(
    name="chat",
    route="chat.agent",
    max_rounds=5,
    temperature=0.2,
    prompt=_chat_prompt,
    tools=_chat_tools,
)


async def _month_snapshot(db: AsyncSession, user_id: uuid.UUID, today: date) -> str:
    """This month so far, for the system prompt: answers "how much did I
    spend" and "what's my top category" without a tool round."""
    try:
        summary = await analytics_service.monthly_summary(
            db, user_id, month=today.strftime("%Y-%m")
        )
        cats = await analytics_service.category_breakdown(
            db,
            user_id,
            date_from=today.replace(day=1),
            date_to=today,
            transaction_type="expense",
            limit=3,
        )
    except Exception:  # noqa: BLE001 — the snapshot is an optimisation, never a failure
        logger.warning("month snapshot failed", exc_info=True)
        return ""
    top = ", ".join(f"{c.category_name} {c.amount:.0f}" for c in cats.items) or "none"
    return (
        f"THIS MONTH ({today:%B %Y}, day 1-{today.day}, in the user's currency)\n"
        f"- Spent {summary.expense:.0f}, income {summary.income:.0f}, "
        f"{summary.transaction_count} transactions\n"
        f"- Top spending categories: {top}"
    )


# What happened to a draft, in words the model can repeat to the user.
_DRAFT_STATES = {
    "proposed": "still a draft, not saved",
    "committed": "saved",
    "cancelled": "discarded, not saved",
    "expired": "expired, not saved",
}
MAX_DRAFTS_IN_PROMPT = 8


def _describe(kind: str, payload: dict[str, Any]) -> str:
    """One line for a draft, from its payload as it stands now: a saved
    draft's payload holds what was saved, the user's edits included."""
    p = payload
    op = str(p.get("op", "create"))
    if kind == "transaction":
        what = {"update": "edit to ", "delete": "delete "}.get(op, "")
        return f"{what}{p.get('merchant_name')} · {p.get('transaction_type')} · {p.get('amount')}"
    if kind == "recurring":
        return f"recurring {p.get('merchant_name')} · {p.get('amount')} · {p.get('frequency')}"
    if kind == "budget":
        return f"budget {p.get('category_name')} · {p.get('amount')} · {p.get('period')}"
    if kind == "distribute":
        if op == "clear":
            return f"undo spreading {p.get('merchant_name')}"
        return f"spread {p.get('merchant_name')} · {p.get('total')} over {p.get('months')} months"
    if kind == "audit":
        names = ", ".join(str(i.get("merchant")) for i in p.get("items") or [])
        return f"{op} recurring payments: {names}"
    return kind


async def _drafts_so_far(db: AsyncSession, session_id: uuid.UUID) -> str:
    """What became of the drafts made earlier in this conversation. The
    history the model sees has only what was said, so without this it
    cannot tell a saved draft from a waiting one ("what did I just add?")."""
    drafts = (
        (
            await db.execute(
                select(AgentProposal)
                .where(AgentProposal.session_id == session_id)
                .order_by(AgentProposal.created_at.desc())
                .limit(MAX_DRAFTS_IN_PROMPT)
            )
        )
        .scalars()
        .all()
    )
    if not drafts:
        return ""
    now = datetime.now(UTC)
    lines = []
    for d in reversed(drafts):  # oldest first
        state = "expired" if d.status == "proposed" and d.expires_at <= now else d.status
        lines.append(f"- {_describe(d.kind, d.payload)}: {_DRAFT_STATES.get(state, state)}")
    return "DRAFTS SO FAR IN THIS CONVERSATION (oldest first)\n" + "\n".join(lines)
