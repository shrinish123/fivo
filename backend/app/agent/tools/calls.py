"""Tools for a voice call.

A call has no card to tap, so its drafts are confirmed in words: the agent
reads the numbered drafts back, and saves them with ``confirm_proposals``
only after a clear yes. The rest (dues, promises, the weekly goal, the
spoken spending summary) save or answer at once, as the call's brief tells
the agent to read back first.

Each handler gets the call's row: what a call saves is tied to it.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.tools import when
from app.agent.tools.errors import ToolError
from app.core import local_time
from app.models.agent_proposal import AgentProposal
from app.models.category import Category
from app.models.transaction import Transaction
from app.models.user import User

if TYPE_CHECKING:
    from app.models.voice_call import VoiceCall


def money(amount: float | Decimal | str) -> str:
    """Speakable amount: 240 not 240.00, 99.5 stays 99.50."""
    value = Decimal(str(amount)).quantize(Decimal("0.01"))
    return str(value.quantize(Decimal(1))) if value == value.to_integral() else str(value)


async def _user(session: AsyncSession, user_id: uuid.UUID) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise ToolError("The user for this call no longer exists")
    return user


# ---------------------------------------------------------------------------
# Drafts waiting for a spoken yes
# ---------------------------------------------------------------------------


# The drafts a call makes and reads back.
SPOKEN_KINDS = ("transaction", "budget")


async def pending_drafts(session: AsyncSession, session_id: uuid.UUID) -> list[AgentProposal]:
    """The call's unsaved drafts in the order they were made: the order the
    agent reads back and the user corrects against."""
    return list(
        (
            await session.execute(
                select(AgentProposal)
                .where(
                    AgentProposal.session_id == session_id,
                    AgentProposal.kind.in_(SPOKEN_KINDS),
                    AgentProposal.status == "proposed",
                    AgentProposal.expires_at > datetime.now(UTC),
                )
                .order_by(AgentProposal.created_at, AgentProposal.id)
            )
        )
        .scalars()
        .all()
    )


def spoken(p: AgentProposal) -> str:
    """One draft as the agent says it."""
    d = p.payload
    if p.kind == "budget":
        line = f"{d['category_name']} budget {money(d['amount'])} a {d['period'][:-2]}"
        if d.get("previous_amount"):
            line += f", was {money(d['previous_amount'])}"
        return line
    line = f"{d['merchant_name']} {money(d['amount'])}"
    if d.get("category_name"):
        line += f" ({d['category_name']})"
    if d.get("transaction_type") == "income":
        line += " income"
    spread = d.get("distribution")
    if spread:
        # Read back with the rest: saying yes saves the spread too. A month
        # the caller named is said back, so a wrong year can be caught.
        line += f", spread over {spread['months']} months"
        if not spread.get("follows_date"):
            line += f" from {date.fromisoformat(str(spread['start_month'])):%B %Y}"
    return line


def _staged(pending: list[AgentProposal]) -> list[dict[str, Any]]:
    """Pending drafts numbered from 1."""
    items: list[dict[str, Any]] = []
    for i, p in enumerate(pending, start=1):
        d = p.payload
        item: dict[str, Any] = {"number": i, "kind": p.kind, "amount": float(d["amount"])}
        if p.kind == "budget":
            item["category"] = d["category_name"]
        else:
            item.update(
                merchant=d["merchant_name"],
                category=d.get("category_name"),
                type=d["transaction_type"],
            )
            if d.get("distribution"):
                item["spread_months"] = d["distribution"]["months"]
                if not d["distribution"].get("follows_date"):
                    item["spread_from"] = str(d["distribution"]["start_month"])[:7]
        items.append(item)
    return items


def readback(pending: list[AgentProposal]) -> str:
    if not pending:
        return "Nothing staged."
    return "; ".join(f"{i}. {spoken(p)}" for i, p in enumerate(pending, start=1))


async def staged(session: AsyncSession, session_id: uuid.UUID) -> list[dict[str, Any]]:
    return _staged(await pending_drafts(session, session_id))


async def with_readback(
    result: dict[str, Any], session: AsyncSession, session_id: uuid.UUID
) -> dict[str, Any]:
    """A draft tool's result as a call needs it: every unsaved draft,
    numbered, to read back before anything is saved."""
    pending = await pending_drafts(session, session_id)
    return {
        **result,
        "summary": f"Staged, not saved yet. Read back and ask to confirm: {readback(pending)}",
        "staged": _staged(pending),
    }


def _pick(pending: list[AgentProposal], numbers: list[int]) -> list[AgentProposal]:
    """The drafts with these read-back numbers; none given means all."""
    if not numbers:
        return pending
    picked: list[AgentProposal] = []
    for n in numbers:
        if not 1 <= n <= len(pending):
            raise ToolError(f"No staged expense number {n}; there are {len(pending)}")
        if pending[n - 1] not in picked:
            picked.append(pending[n - 1])
    return picked


class DraftNumbersArgs(BaseModel):
    numbers: list[int] = Field(
        default_factory=list,
        description=(
            "The draft numbers from the latest read-back, e.g. [1, 3]. Leave "
            "empty for all of them."
        ),
    )


async def confirm_proposals(
    args: DraftNumbersArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    call: VoiceCall,
) -> dict[str, Any]:
    """Save drafts the user said yes to. Saving the same drafts twice saves
    once: a saved draft is no longer pending."""
    from app.services import agent_service, voice_call_service

    user = await _user(session, user_id)
    pending = await pending_drafts(session, session_id)
    if not pending:
        # A second yes to drafts just saved, or nothing to say yes to? The
        # latest draft tells: saved, or dropped (or there never was one).
        latest = await session.scalar(
            select(AgentProposal.status)
            .where(
                AgentProposal.session_id == session_id,
                AgentProposal.kind.in_(SPOKEN_KINDS),
            )
            .order_by(AgentProposal.created_at.desc(), AgentProposal.id.desc())
            .limit(1)
        )
        if latest == "committed":
            return {"summary": "Already saved. Nothing new to save.", "saved": []}
        return {"summary": "Nothing was staged, so nothing to save.", "saved": []}

    saved: list[str] = []
    for p in _pick(pending, args.numbers):
        line = spoken(p)
        try:
            result = await agent_service.commit_proposal(session, user_id, p.id)
        except ValueError as exc:  # expired, or saved by another request meanwhile
            raise ToolError(str(exc)) from exc
        if p.kind == "transaction":
            txn_id = (result.get("resource") or {}).get("id")
            txn = await session.get(Transaction, uuid.UUID(str(txn_id))) if txn_id else None
            if txn is not None:
                txn.voice_call_id = call.id
            line = f"{p.payload['merchant_name']} {money(p.payload['amount'])}"
        saved.append(line)

    logged = await voice_call_service.todays_transactions(session, user)
    spent = sum(t["amount"] for t in logged if t["type"] == "expense")
    alerts = await voice_call_service.call_budget_alerts(session, user)
    summary = f"Saved {len(saved)}: {', '.join(saved)}. Spent today: {money(spent)}."
    if alerts:
        summary += " Budget heads-up: " + ", ".join(
            f"{a['category']} at {a['percentage_used']}%" for a in alerts
        )
    return {"summary": summary, "saved": saved, "spent_today": spent, "budget_alerts": alerts}


async def discard_proposals(
    args: DraftNumbersArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    call: VoiceCall,
) -> dict[str, Any]:
    from app.services import agent_service

    pending = await pending_drafts(session, session_id)
    if not pending:
        return {"summary": "Nothing was staged.", "staged": []}
    for p in _pick(pending, args.numbers):
        try:
            await agent_service.cancel_proposal(session, user_id, p.id)
        except ValueError as exc:  # saved by another request meanwhile
            raise ToolError(str(exc)) from exc
    left = await pending_drafts(session, session_id)
    return {"summary": f"Discarded. Still staged: {readback(left)}", "staged": _staged(left)}


# ---------------------------------------------------------------------------
# spending_summary
# ---------------------------------------------------------------------------


class SpendingSummaryArgs(BaseModel):
    period: Literal["today", "week", "month"] = Field(
        default="month", description="today, week (since Monday) or month (since the 1st)."
    )


async def spending_summary(
    args: SpendingSummaryArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    call: VoiceCall,
) -> dict[str, Any]:
    """Spending by the user's own calendar days. The chat's analytics tools
    count a day in UTC, which puts an early-morning expense in India on the
    day before, so a call can't use them for "today" yet."""
    from app.services import voice_call_service

    user = await _user(session, user_id)
    today = local_time.local_now(user).date()
    first_day = {
        "today": today,
        "week": today - timedelta(days=today.weekday()),
        "month": today.replace(day=1),
    }[args.period]
    start, _ = local_time.local_day_bounds(user, first_day)
    _, end = local_time.local_day_bounds(user, today)
    total_col = func.sum(Transaction.amount).label("total")
    rows = (
        await session.execute(
            select(func.coalesce(Category.name, "Uncategorized"), total_col)
            .select_from(Transaction)
            .outerjoin(Category, Transaction.category_id == Category.id)
            .where(
                Transaction.user_id == user.id,
                Transaction.transaction_type == "expense",
                Transaction.occurred_at >= start,
                Transaction.occurred_at < end,
            )
            .group_by(Category.name)
            .order_by(desc(total_col))
        )
    ).all()
    top: list[dict[str, Any]] = [
        {"category": name, "amount": float(amount)} for name, amount in rows[:3]
    ]
    total = sum(float(amount) for _, amount in rows)
    alerts = await voice_call_service.budget_alerts(session, user)
    label = {"today": "Today", "week": "This week", "month": "This month"}[args.period]
    summary = f"{label} you spent {money(total)}."
    if top:
        summary += " Top: " + ", ".join(f"{c['category']} {money(c['amount'])}" for c in top)
    if alerts:
        summary += ". Budgets near/over limit: " + ", ".join(
            f"{a['category']} {a['percentage_used']}%" for a in alerts
        )
    return {"summary": summary, "total": total, "top_categories": top, "budget_alerts": alerts}


# ---------------------------------------------------------------------------
# Dues, promises and the weekly goal
# ---------------------------------------------------------------------------


def _blank_is_none(v: Any) -> Any:
    """A model with nothing to say for an optional field sends "" or "none"."""
    return None if isinstance(v, str) and v.strip().lower() in ("", "none", "null") else v


class MarkDuePaidArgs(BaseModel):
    which: int = Field(..., description="The due's [number] from 'Loan and card dues'.")
    amount: float | None = Field(
        default=None,
        description="Only when they paid another amount than the one due, e.g. a card's minimum.",
    )

    _blank = field_validator("amount", mode="before")(_blank_is_none)


async def mark_due_paid(
    args: MarkDuePaidArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    call: VoiceCall,
) -> dict[str, Any]:
    from app.services import loan_service

    user = await _user(session, user_id)
    return dict(await loan_service.pay_by_voice(session, call, user, args.which, args.amount))


class RecordPromiseArgs(BaseModel):
    which: int = Field(..., description="The due's [number] from 'Loan and card dues'.")
    intent: Literal["will_pay", "partial", "cannot"]
    amount: float | None = Field(default=None, description="For partial: how much.")
    pay_by: when.PayBy = Field(
        default=None,
        description="For will_pay: the day in the user's words ('today', 'friday', 'the 5th').",
    )
    reason: str | None = Field(default=None, description="For cannot: why, in a few words.")

    _blank = field_validator("amount", "pay_by", "reason", mode="before")(_blank_is_none)


async def record_promise(
    args: RecordPromiseArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    call: VoiceCall,
) -> dict[str, Any]:
    from app.services import loan_service

    user = await _user(session, user_id)
    return dict(
        await loan_service.record_promise(
            session, call, user, args.which, args.intent, args.amount, args.pay_by, args.reason
        )
    )


class SetWeeklyGoalArgs(BaseModel):
    category: str = Field(
        default="all", description="A category name, or 'all' for total spending."
    )
    amount: float = Field(..., description="The cap for the seven days.")


async def set_weekly_goal(
    args: SetWeeklyGoalArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    call: VoiceCall,
) -> dict[str, Any]:
    from app.services import review_service

    user = await _user(session, user_id)
    return await review_service.set_goal(session, call, user, args.category, args.amount)
