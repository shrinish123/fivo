"""Settings for each surface that talks to the agent core (design D2.5):
the chat, and a voice call.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import call_briefs, history, tool_routing
from app.agent.core import DRAFT_NOTE, Surface, Turn, WriteCheck
from app.agent.system_prompt import UserContext, agent_prompt, filing_block
from app.core import local_time
from app.guardrails import write_safety
from app.models.agent_proposal import AgentProposal
from app.services import (
    analytics_service,
    category_service,
    fact_service,
    merchant_category_service,
)

logger = logging.getLogger(__name__)


KEEP_TOOLS = ("remember", "forget")


async def _chat_prompt(db: AsyncSession, turn: Turn) -> str:
    """The agent prompt, with a THIS MONTH snapshot that answers the
    commonest questions without a tool call. Today is the user's own date:
    in UTC, "today" is still yesterday for someone in India until 5:30 am."""

    ctx = UserContext(
        first_name=turn.user.first_name,
        preferred_currency=turn.user.preferred_currency,
        today=local_time.local_now(turn.user).date(),
    )
    tz = local_time.user_tz(turn.user)
    kept = fact_service.prompt_block(
        await fact_service.active(db, turn.user.id, turn.session_id), tz
    )
    return agent_prompt(
        ctx,
        await _month_snapshot(db, turn.user.id, ctx.today),
        await _filing(db, turn.user.id),
        await _drafts_so_far(db, turn.session_id),
        kept,
    )


def _chat_tools(turn: Turn) -> list[str]:
    """The most-used tools, and the groups this message or the conversation
    so far points at; ``search_tools`` finds any other tool mid-turn."""
    earlier = history.texts(turn.history[:-1])
    # Anything the user says may be a correction or a plan to keep.
    return [*tool_routing.select_tools(turn.text, earlier), *KEEP_TOOLS]


CHAT = Surface(
    name="chat",
    route="chat.agent",
    max_rounds=5,
    temperature=0.2,
    prompt=_chat_prompt,
    tools=_chat_tools,
    draft_note=DRAFT_NOTE,
    # A merchant rule saves at once: if the reply after it fails, say so.
    saved_fallback=lambda _language: "That's saved.",
    # Longer than any remark seen before a tool call, shorter than an
    # answer worth streaming.
    opening_chars=200,
)


# ---------------------------------------------------------------------------
# Voice call
# ---------------------------------------------------------------------------

_CALL_TOOLS = (
    "propose_create_transaction",
    "confirm_proposals",
    "discard_proposals",
    "spending_summary",
    "mark_due_paid",
    "record_promise",
    "set_weekly_goal",
)

# Spoken when the reply fails after something was drafted this turn.
_CALL_DRAFT_FALLBACK = {
    "en": "I've put that down as a draft. Shall I save it?",
    "hi": "वो draft में आ गया है। Save कर दूँ?",
    "hinglish": "Woh draft mein aa gaya hai. Save kar doon?",
}
# Spoken when the reply fails after something was saved this turn.
_CALL_SAVED_FALLBACK = {
    "en": "That's done. Anything else?",
    "hi": "हो गया। और कुछ?",
    "hinglish": "Ho gaya. Aur kuch?",
}
# Spoken when a turn used up its tool rounds without an answer.
_CALL_EXHAUSTED = {
    "en": "Sorry, I got stuck there. Could you say that once more?",
    "hi": "माफ़ कीजिए, कुछ अटक गया। एक बार फिर बताइए?",
    "hinglish": "Sorry, kuch atak gaya. Ek baar phir bataiye?",
}


async def _call_prompt(db: AsyncSession, turn: Turn) -> str:
    assert turn.call is not None
    return await call_briefs.render(db, turn.call, turn.user)


def _call_tools(turn: Turn) -> list[str]:
    """A short fixed set. The budget tool only while the user has allowed
    budget changes on calls (the registry checks the setting too)."""
    names = list(_CALL_TOOLS)
    if turn.user.call_budget_edits:
        names.append("propose_set_budget")
    return names


async def _claim_cannot_be_true(db: AsyncSession, turn: Turn) -> bool:
    """A reply said "saved" twice with no tool behind it. It can still be
    true when it reports an earlier turn's save: nothing is waiting for a
    yes, and the call has saved something."""
    assert turn.call is not None
    return await call_briefs.claim_cannot_be_true(db, turn.call)


VOICE_CALL = Surface(
    name="voice_call",
    route="voice.agent",
    max_rounds=3,
    temperature=0.2,
    prompt=_call_prompt,
    tools=_call_tools,
    # A caller hears every wait as silence, and most of what they say
    # ("auto 240", "haan") passes the rules without the classifier.
    guard_wait_s=0.6,
    # No card to tap: the reply itself says "saved", so every turn is
    # checked for a save no tool made.
    write_check=WriteCheck(
        applies=lambda _text: True,
        claims=write_safety.claims_saved,
        nudge=write_safety.CALL_NUDGE,
        safe_reply=lambda language: write_safety.CALL_SAFE_REPLY[language],
        # A draft is not a save, and a confirm that found nothing to save
        # saved nothing.
        backs=lambda spec, result: spec.commits and result.get("saved") != [],
        certainly_false=_claim_cannot_be_true,
    ),
    hold_rounds=True,
    search_tools=False,
    draft_fallback=lambda language: _CALL_DRAFT_FALLBACK[language],
    saved_fallback=lambda language: _CALL_SAVED_FALLBACK[language],
    exhausted_reply=lambda language: _CALL_EXHAUSTED[language],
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
    ranked = [c for c in cats.items if not c.is_rest]
    top = ", ".join(f"{n}. {c.category_name} {c.amount:.0f}" for n, c in enumerate(ranked, 1))
    rest = next((c for c in cats.items if c.is_rest), None)
    if rest:
        top += f" (the other {rest.categories} categories together: {rest.amount:.0f})"
    return (
        f"THIS MONTH ({today:%B %Y}, day 1-{today.day}, in the user's currency)\n"
        f"- Spent {summary.expense:.0f}, income {summary.income:.0f}, "
        f"{summary.transaction_count} transactions\n"
        f"- Biggest spending categories, in order: {top or 'none'}"
    )


async def _filing(db: AsyncSession, user_id: uuid.UUID) -> str:
    """The user's categories and merchant rules, so a draft comes with a
    category and a rule is followed without a lookup round."""
    try:
        categories = await category_service.list_categories(db, user_id)
        rules = await merchant_category_service.rules(db, user_id)
    except Exception:  # noqa: BLE001 — like the snapshot, never a failure
        logger.warning("filing block failed", exc_info=True)
        return ""
    return filing_block([c.name for c in categories], rules)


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
        spread = p.get("distribution")
        over = f" · spread over {spread.get('months')} months" if isinstance(spread, dict) else ""
        line = f"{what}{p.get('merchant_name')} · {p.get('transaction_type')} · {p.get('amount')}"
        return line + over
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
