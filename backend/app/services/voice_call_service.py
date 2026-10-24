"""Daily check-in phone calls (Bolna) — everything except HTTP plumbing.

Flow of one call:

1. ``start_call`` inserts a ``voice_calls`` row + an agent chat session,
   commits, then asks Bolna to dial. The row id travels to Bolna as the
   ``fivo_call_id`` prompt variable, together with a short spoken-context
   summary so the agent can open with "you've logged X today, anything
   else?" without a tool round-trip.
2. During the conversation Bolna calls the tool endpoints. Each request
   carries ``fivo_call_id`` back; ``resolve_call`` turns it into the call
   row + user. Writes reuse the agent's proposal machinery: expenses are
   *staged* as ``agent_proposals`` rows in the call's chat session and
   only committed when the user says yes (``confirm_staged``). That keeps
   the app's "nothing money-changing without explicit confirmation" rule —
   the confirmation is just spoken instead of clicked.
3. When the call ends Bolna posts the execution to the webhook;
   ``ingest_webhook`` stores status/cost/recording and copies the
   transcript into the chat session so the call reads like any other
   agent conversation in the app.

Tool results are compact dicts meant to be *spoken from*, so they carry a
pre-rendered ``summary`` line next to the raw fields.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import call_briefs, languages
from app.agent.tools import reads, writes
from app.models.agent_proposal import AgentProposal
from app.models.category import Category
from app.models.chat import ChatMessage, ChatSession
from app.models.transaction import Transaction
from app.models.user import User
from app.models.voice_call import VoiceCall
from app.services import agent_service, bolna_client

logger = logging.getLogger(__name__)

# Recurring rules due within this many days get mentioned on the call.
DUE_SOON_DAYS = 3
# A merchant needs this many hits in the lookback to count as "usual" —
# the agent uses these to jog memory ("auto liya tha aaj?").
USUAL_MIN_COUNT = 3
USUAL_LOOKBACK_DAYS = 30

# Bolna statuses after which nothing more will happen on the call.
FINAL_STATUSES = frozenset(
    {"completed", "no-answer", "busy", "failed", "canceled", "stopped", "error", "balance-low"}
)


# Bolna creates a web call's execution at mint time and leaves it
# "in-progress" forever if the browser never joins (mic denied, tab
# closed). Check-in calls run a few minutes, so a web call still open
# past this is treated as abandoned; a late final webhook overwrites it.
WEB_CALL_STALE_AFTER = timedelta(minutes=15)
WEB_CALL_NEVER_CONNECTED = "The web call never connected"

# A row is committed before Bolna is asked to dial; if the process dies in
# between, it sits in "pending" with no execution to sync from. Same window.
CALL_NEVER_STARTED = "The call never started"


class CallToolError(Exception):
    """A tool request that can't be served. The message is spoken-safe:
    the endpoint hands it back to the agent as ``{"ok": false, "error"}``."""


# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------


def user_tz(user: User) -> ZoneInfo:
    try:
        return ZoneInfo(user.timezone or "UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def local_now(user: User, now: datetime | None = None) -> datetime:
    return (now or datetime.now(UTC)).astimezone(user_tz(user))


def _local_day_bounds(user: User, day: date) -> tuple[datetime, datetime]:
    """[start, end) of a local calendar day, as aware datetimes."""
    tz = user_tz(user)
    start = datetime.combine(day, time.min, tzinfo=tz)
    return start, start + timedelta(days=1)


def _money(amount: float | Decimal) -> str:
    """Speakable amount: 240 not 240.00, 99.5 stays 99.50."""
    value = Decimal(str(amount)).quantize(Decimal("0.01"))
    return str(value.quantize(Decimal(1))) if value == value.to_integral() else str(value)


# ---------------------------------------------------------------------------
# Call lifecycle
# ---------------------------------------------------------------------------


async def create_call(
    session: AsyncSession,
    user: User,
    *,
    trigger: Literal["scheduled", "retry", "manual", "inbound", "web"],
    kind: Literal["daily", "review", "reminder"] = "daily",
    now: datetime | None = None,
) -> VoiceCall:
    """Insert the call row + its chat session (flushed, not committed).

    For trigger='scheduled' a second row for the same local day violates
    ``uq_voice_calls_scheduled_per_day`` — callers that race (the
    scheduler) wrap this in a savepoint and treat IntegrityError as
    "already called today".
    """
    today = local_now(user, now).date()
    chat = ChatSession(
        user_id=user.id,
        kind="agent",
        title=(
            f"Weekly review · {today.strftime('%d %b')}"
            if kind == "review"
            else f"EMI reminder · {today.strftime('%d %b')}"
            if kind == "reminder"
            else f"{'Web call' if trigger == 'web' else 'Phone call'} · {today.strftime('%d %b')}"
        ),
    )
    session.add(chat)
    await session.flush()

    call = VoiceCall(
        user_id=user.id,
        session_id=chat.id,
        trigger=trigger,
        kind=kind,
        call_date=today,
        language=user.call_language,
        status="pending",
    )
    session.add(call)
    await session.flush()
    await session.refresh(call)
    return call


def _opener(context: dict[str, Any], language: str) -> str:
    """Question spoken right after the welcome line, so the user hears a
    prompt immediately instead of waiting on the first LLM turn."""
    return languages.daily_opener(language, len(context["logged_today"]))


async def _call_user_data(session: AsyncSession, call: VoiceCall, user: User) -> dict[str, Any]:
    """Prompt variables for the agent — identical for phone and web calls.
    `call_brief` is the per-kind goal + call flow (app/agent/briefs)."""
    from app.services import review_service  # imports this module

    if call.kind == "review":
        recap = await review_service.recap(session, user)
        summary = recap["summary"]
        opener = review_service.review_opener(recap, call.language)
    elif call.kind == "reminder":
        from app.services import loan_service

        summary, opener = await loan_service.reminder_context(session, user, call.language)
        if not opener:
            opener = _opener(await get_today_context(session, call, user), call.language)
    else:
        context = await get_today_context(session, call, user)
        summary = context["summary"]
        opener = _opener(context, call.language)
    return {
        "fivo_call_id": str(call.id),
        "user_name": user.first_name,
        "greeting": languages.greeting(call.language, user.first_name),
        "today": local_now(user).strftime("%A, %d %B"),
        "today_context": summary,
        "opener": opener,
        "call_brief": call_briefs.brief(call.kind, call.language),
    }


async def dial(session: AsyncSession, call: VoiceCall, user: User) -> VoiceCall:
    """Ask Bolna to ring the user for an already-committed call row.

    The row must be committed first: Bolna can hit the tool endpoints
    within a second of answering, and those look the row up by id.
    """
    if not user.phone_number:
        call.status = "error"
        call.error = "User has no phone number"
        await session.commit()
        return call

    user_data = await _call_user_data(session, call, user)
    try:
        call.bolna_execution_id = await bolna_client.start_call(
            recipient_phone_number=user.phone_number,
            language=call.language,
            user_data=user_data,
        )
        call.status = "dialing"
    except bolna_client.BolnaError as exc:
        logger.warning("bolna dial failed for call %s: %s", call.id, exc)
        call.status = "error"
        call.error = str(exc)
    await session.commit()
    return call


async def start_call(
    session: AsyncSession,
    user: User,
    *,
    trigger: Literal["scheduled", "manual"],
    kind: Literal["daily", "review", "reminder"] = "daily",
) -> VoiceCall:
    """Create + commit + dial. The one-shot path for 'call me now'."""
    call = await create_call(session, user, trigger=trigger, kind=kind)
    await session.commit()
    return await dial(session, call, user)


async def start_web_call(
    session: AsyncSession, user: User, kind: Literal["daily", "review", "reminder"] = "daily"
) -> tuple[VoiceCall, dict[str, Any]]:
    """Create + commit a ``web`` call row, then mint the browser's Web Call
    SDK session for it. Returns the row and the session to hand back.

    Minting doesn't connect anything: the call only starts when the
    browser joins with the session, so the row stays ``pending`` until
    Bolna reports on it (see ``WEB_CALL_STALE_AFTER`` for never-joined
    sessions). Raises ``BolnaError`` (row marked ``error``)
    if Bolna won't mint.
    """
    call = await create_call(session, user, trigger="web", kind=kind)
    await session.commit()

    user_data = await _call_user_data(session, call, user)
    try:
        web_session = await bolna_client.mint_web_session(
            language=call.language, user_data=user_data
        )
    except bolna_client.BolnaError as exc:
        logger.warning("bolna web session mint failed for call %s: %s", call.id, exc)
        call.status = "error"
        call.error = str(exc)
        await session.commit()
        raise
    call.bolna_execution_id = str(web_session["run_id"])
    await session.commit()
    return call, web_session


async def cancel_web_call(
    session: AsyncSession, user_id: uuid.UUID, call_id: uuid.UUID
) -> VoiceCall:
    """The browser hung up before the agent answered. Close the row now
    rather than wait for Bolna to time the session out."""
    call = await get_call(session, user_id, call_id)
    if call.trigger != "web":
        raise CallToolError("Only web calls can be cancelled")
    if call.status not in FINAL_STATUSES:
        call.status = "canceled"
        call.error = WEB_CALL_NEVER_CONNECTED
        await session.commit()
    return call


async def resolve_call(session: AsyncSession, fivo_call_id: str) -> tuple[VoiceCall, User]:
    """Map the ``fivo_call_id`` Bolna echoes on every tool call to the
    call row + its user. Unsubstituted template text (e.g. a web test
    call started without user_data) fails the UUID parse — same error.
    """
    try:
        call_id = uuid.UUID(fivo_call_id.strip())
    except (ValueError, AttributeError):
        raise CallToolError("Unknown call — fivo_call_id missing or malformed") from None

    call = await session.get(VoiceCall, call_id)
    if call is None:
        raise CallToolError("Unknown call — no such fivo_call_id")
    user = await session.get(User, call.user_id)
    if user is None or not user.is_active:
        raise CallToolError("The user for this call no longer exists")
    if call.session_id is None:
        raise CallToolError("This call has no chat session to stage expenses in")
    return call, user


# ---------------------------------------------------------------------------
# Tool: get_today_context
# ---------------------------------------------------------------------------


async def _todays_transactions(session: AsyncSession, user: User) -> list[dict[str, Any]]:
    start, end = _local_day_bounds(user, local_now(user).date())
    rows = (
        await session.execute(
            select(
                Transaction.merchant_name,
                Transaction.amount,
                Transaction.transaction_type,
                Category.name,
            )
            .outerjoin(Category, Transaction.category_id == Category.id)
            .where(
                Transaction.user_id == user.id,
                Transaction.occurred_at >= start,
                Transaction.occurred_at < end,
            )
            .order_by(Transaction.occurred_at)
        )
    ).all()
    return [{"merchant": m, "amount": float(a), "type": t, "category": c} for m, a, t, c in rows]


async def _tracks_income(session: AsyncSession, user: User) -> bool:
    """Ask about money coming in only for someone repaying a loan or
    sharing with a lender — cash flow is what matters to them."""
    from app.models.lender import BorrowerLink
    from app.models.loan import Loan

    loan = await session.scalar(
        select(Loan.id).where(Loan.user_id == user.id, Loan.is_active.is_(True)).limit(1)
    )
    if loan is not None:
        return True
    link = await session.scalar(
        select(BorrowerLink.id)
        .where(BorrowerLink.user_id == user.id, BorrowerLink.status == "active")
        .limit(1)
    )
    return link is not None


async def _usual_merchants(session: AsyncSession, user: User) -> list[dict[str, Any]]:
    since = datetime.now(UTC) - timedelta(days=USUAL_LOOKBACK_DAYS)
    count = func.count().label("n")
    rows = (
        await session.execute(
            select(Transaction.merchant_name, count, func.avg(Transaction.amount))
            .where(
                Transaction.user_id == user.id,
                Transaction.transaction_type == "expense",
                Transaction.occurred_at >= since,
            )
            .group_by(Transaction.merchant_name)
            .having(count >= USUAL_MIN_COUNT)
            .order_by(desc(count))
            .limit(5)
        )
    ).all()
    return [
        {"merchant": m, "times_last_30_days": n, "typical_amount": round(float(avg))}
        for m, n, avg in rows
    ]


async def _due_soon(session: AsyncSession, user: User) -> list[dict[str, Any]]:
    result = await reads.list_recurring(
        reads.ListRecurringArgs(status="active"), session=session, user_id=user.id
    )
    today = local_now(user).date()
    horizon = today + timedelta(days=DUE_SOON_DAYS)
    due: list[dict[str, Any]] = []
    for r in result["items"]:
        if r["type"] != "expense" or not r["next_run_date"]:
            continue
        run = date.fromisoformat(r["next_run_date"])
        if today < run <= horizon:
            due.append({"merchant": r["merchant"], "amount": r["amount"], "due": run.isoformat()})
    return due


async def _call_budget_alerts(session: AsyncSession, user: User) -> list[dict[str, Any]]:
    """The budget heads-up calls volunteer — none if the user turned it off.
    (Asked outright, spending_summary still answers with budgets.)"""
    return await _budget_alerts(session, user) if user.call_budget_alerts else []


async def _budget_alerts(session: AsyncSession, user: User) -> list[dict[str, Any]]:
    result = await reads.list_budgets(reads.ListBudgetsArgs(), session=session, user_id=user.id)
    return [
        {
            # An overall (all-categories) budget has no category name.
            "category": b["category"] or "Overall",
            "percentage_used": round(b["percentage_used"]),
            "remaining": b["remaining"],
        }
        for b in result.get("items", [])
        if b.get("status") in ("warning", "exceeded")
    ]


async def get_today_context(session: AsyncSession, call: VoiceCall, user: User) -> dict[str, Any]:
    from app.services import loan_service, review_service, streak_service  # import this module

    logged = await _todays_transactions(session, user)
    staged = await _staged_items(session, call)
    usual = await _usual_merchants(session, user)
    due = await _due_soon(session, user)
    alerts = await _call_budget_alerts(session, user)

    spent = sum(t["amount"] for t in logged if t["type"] == "expense")
    parts = []
    if logged:
        listed = ", ".join(f"{t['merchant']} {_money(t['amount'])}" for t in logged)
        parts.append(f"Already logged today: {listed} (total spent {_money(spent)}).")
    else:
        parts.append("Nothing logged yet today.")
    if staged:
        parts.append(f"{len(staged)} expense(s) staged on this call, not yet confirmed.")
    if usual:
        parts.append("Usual spends: " + ", ".join(u["merchant"] for u in usual) + ".")
    if due:
        parts.append(
            "Due soon: " + ", ".join(f"{d['merchant']} {_money(d['amount'])}" for d in due) + "."
        )
    goal = await review_service.goal_line(session, user) if user.call_goal_updates else None
    streak = await streak_service.streak_line(session, user) if user.streaks_enabled else None
    if streak:
        parts.append(streak)
    dues = await loan_service.dues_line(session, user)
    if dues:
        parts.append(dues)
    if not any(t["type"] == "income" for t in logged) and await _tracks_income(session, user):
        parts.append(
            "Income: nothing logged as coming in today. After the spends, ask once whether "
            "any money came in (wages, sales, payments) and log it with type income."
        )
    if user.call_retry_enabled and await streak_service.missed_yesterday(session, user):
        parts.append(
            "Yesterday has nothing logged. Once today's spends are saved, offer once to add"
            " yesterday's (stage them with day 'yesterday')."
        )
    if goal:
        parts.append(goal)
    if user.call_budget_edits:
        parts.append(
            "Budgets: they can set or change a monthly budget on this call (set_budget), "
            "after you read it back and they say yes."
        )
    if alerts:
        parts.append(
            "Budgets near/over limit: "
            + ", ".join(f"{a['category']} {a['percentage_used']}%" for a in alerts)
            + "."
        )

    return {
        "summary": " ".join(parts),
        "logged_today": logged,
        "spent_today": spent,
        "staged": staged,
        "usual_merchants": usual,
        "due_soon": due,
        "budget_alerts": alerts,
    }


# ---------------------------------------------------------------------------
# Tools: stage_expenses / confirm_staged / discard_staged
# ---------------------------------------------------------------------------


class SpokenExpense(BaseModel):
    """One expense as the voice agent extracts it from speech."""

    merchant: str = Field(..., min_length=1, max_length=200)
    amount: float = Field(..., gt=0)
    category: str | None = None
    payment_method: Literal["upi", "cash", "card", "bank_transfer", "wallet"] = "upi"
    type: Literal["expense", "income"] = "expense"
    day: Literal["today", "yesterday"] = "today"
    note: str | None = Field(default=None, max_length=500)


_FIELD_ALIASES = {"payment": "payment_method", "paid": "payment_method", "date": "day"}


def _parse_line_items(text: str) -> list[dict[str, Any]]:
    """Parse the quote-free wire format the call agent is told to use:
    ``merchant:Auto|amount:240|category:Transport; merchant:Chai|amount:30``.

    Why not JSON: Bolna builds the request body by %-substituting the
    LLM's value into a JSON *string template*, so a JSON array (full of
    double quotes) would land unescaped inside a JSON string and corrupt
    the whole body. This format has nothing that needs escaping.
    """
    items: list[dict[str, Any]] = []
    for chunk in re.split(r"[;\n]", text):
        if not chunk.strip():
            continue
        item: dict[str, Any] = {}
        for field in chunk.split("|"):
            key, sep, value = field.partition(":")
            key = key.strip().lower()
            if not sep or not key:
                continue
            item[_FIELD_ALIASES.get(key, key)] = value.strip()
        if "amount" in item:
            item["amount"] = re.sub(r"(?i)rs\.?|inr|₹|,|\s", "", item["amount"])
        for key in ("payment_method", "type", "day"):
            if key in item:
                item[key] = item[key].lower()
        items.append(item)
    return items


def _parse_expenses(text: str) -> list[SpokenExpense]:
    """Accepts the line-item format (what the agent sends) or JSON — an
    array, or a bare object since LLMs drop brackets for single items."""
    raw: Any
    try:
        raw = json.loads(text)
    except json.JSONDecodeError:
        raw = _parse_line_items(text)
    if isinstance(raw, dict):
        raw = raw.get("expenses", [raw])
    if not isinstance(raw, list) or not raw:
        raise CallToolError("expenses is empty — nothing to stage")
    try:
        return [SpokenExpense.model_validate(item) for item in raw]
    except PydanticValidationError as exc:
        raise CallToolError(f"Invalid expense: {exc.errors()[0]['msg']}") from None


def _occurred_at(user: User, day: str) -> datetime:
    """'today' → now. 'yesterday' → 8pm local yesterday: a stable,
    clearly-yesterday timestamp, since nobody remembers the exact time."""
    now = local_now(user)
    if day == "yesterday":
        return datetime.combine(now.date() - timedelta(days=1), time(20, 0), tzinfo=now.tzinfo)
    return now


async def _call_proposals(session: AsyncSession, call: VoiceCall) -> list[AgentProposal]:
    """Every transaction proposal on this call, in staging order.

    Ordered by the ``call_seq`` stamped at staging time, not created_at:
    rows staged in one request share a transaction timestamp, and the
    user corrects by number ("number 2 was 150"), so the order must be
    exactly the order they were spoken.
    """
    rows = (
        (
            await session.execute(
                select(AgentProposal).where(
                    AgentProposal.session_id == call.session_id,
                    AgentProposal.kind == "transaction",
                )
            )
        )
        .scalars()
        .all()
    )
    return sorted(rows, key=lambda p: int(p.payload.get("call_seq", 0)))


async def _pending_proposals(session: AsyncSession, call: VoiceCall) -> list[AgentProposal]:
    return [p for p in await _call_proposals(session, call) if p.status == "proposed"]


async def _staged_items(session: AsyncSession, call: VoiceCall) -> list[dict[str, Any]]:
    """Pending proposals numbered from 1 — the numbering the agent reads
    back and the user corrects against ("number 2 was 150")."""
    return [
        {
            "number": i,
            "merchant": p.payload["merchant_name"],
            "amount": float(p.payload["amount"]),
            "category": p.payload.get("category_name"),
            "type": p.payload["transaction_type"],
        }
        for i, p in enumerate(await _pending_proposals(session, call), start=1)
    ]


def _readback(items: list[dict[str, Any]]) -> str:
    if not items:
        return "Nothing staged."
    return "; ".join(
        f"{i['number']}. {i['merchant']} {_money(i['amount'])}"
        + (f" ({i['category']})" if i["category"] else "")
        + (" income" if i["type"] == "income" else "")
        for i in items
    )


async def stage_expenses(
    session: AsyncSession, call: VoiceCall, user: User, expenses: str
) -> dict[str, Any]:
    spoken = _parse_expenses(expenses)
    assert call.session_id is not None  # guaranteed by resolve_call
    seq = len(await _call_proposals(session, call))
    for e in spoken:
        result = await writes.propose_create_transaction(
            writes.ProposeCreateTransactionArgs(
                merchant=e.merchant,
                amount=e.amount,
                transaction_type=e.type,
                category=e.category,
                occurred_at=_occurred_at(user, e.day),
                description=e.note,
                payment_method=e.payment_method,
            ),
            session=session,
            user_id=user.id,
            session_id=call.session_id,
        )
        if result.get("ok") is False:
            raise CallToolError(str(result.get("error")))
        # commit_proposal reads only named payload keys, so the extra
        # ordering key rides along harmlessly.
        seq += 1
        proposal = await session.get(AgentProposal, uuid.UUID(result["proposal_id"]))
        assert proposal is not None
        proposal.payload = {**proposal.payload, "call_seq": seq}
    await session.flush()

    staged = await _staged_items(session, call)
    return {
        "summary": f"Staged, not saved yet. Read back and ask to confirm: {_readback(staged)}",
        "staged": staged,
    }


def _select(items: list[AgentProposal], which: str) -> list[AgentProposal]:
    """'all' or comma-separated 1-based numbers from the readback."""
    if which.strip().lower() in ("", "all"):
        return items
    picked: list[AgentProposal] = []
    for token in which.replace(" ", "").split(","):
        if not token.isdigit() or not 1 <= int(token) <= len(items):
            raise CallToolError(f"No staged expense number {token}; there are {len(items)}")
        picked.append(items[int(token) - 1])
    return picked


async def confirm_staged(
    session: AsyncSession, call: VoiceCall, user: User, which: str = "all"
) -> dict[str, Any]:
    pending = await _pending_proposals(session, call)
    if not pending:
        return {"summary": "Nothing was staged, so nothing to save.", "saved": []}

    saved: list[str] = []
    for p in _select(pending, which):
        result = await agent_service.commit_proposal(session, user.id, p.id)
        txn_id = (result.get("resource") or {}).get("id")
        if txn_id:
            txn = await session.get(Transaction, uuid.UUID(str(txn_id)))
            if txn is not None:
                txn.voice_call_id = call.id
        saved.append(f"{p.payload['merchant_name']} {_money(Decimal(p.payload['amount']))}")

    logged = await _todays_transactions(session, user)
    spent = sum(t["amount"] for t in logged if t["type"] == "expense")
    alerts = await _call_budget_alerts(session, user)
    summary = f"Saved {len(saved)}: {', '.join(saved)}. Spent today: {_money(spent)}."
    if alerts:
        summary += " Budget heads-up: " + ", ".join(
            f"{a['category']} at {a['percentage_used']}%" for a in alerts
        )
    return {"summary": summary, "saved": saved, "spent_today": spent, "budget_alerts": alerts}


async def discard_staged(
    session: AsyncSession, call: VoiceCall, user: User, which: str
) -> dict[str, Any]:
    pending = await _pending_proposals(session, call)
    if not pending:
        return {"summary": "Nothing was staged.", "staged": []}
    for p in _select(pending, which):
        await agent_service.cancel_proposal(session, user.id, p.id)
    staged = await _staged_items(session, call)
    return {"summary": f"Discarded. Still staged: {_readback(staged)}", "staged": staged}


# ---------------------------------------------------------------------------
# Tool: spending_summary
# ---------------------------------------------------------------------------


async def spending_summary(
    session: AsyncSession, user: User, period: Literal["today", "week", "month"]
) -> dict[str, Any]:
    # Queried directly rather than via reads.category_breakdown: the
    # analytics query behind that buckets by month, so a today/this-week
    # window starting mid-month comes back empty.
    today = local_now(user).date()
    first_day = {
        "today": today,
        "week": today - timedelta(days=today.weekday()),
        "month": today.replace(day=1),
    }[period]
    start, _ = _local_day_bounds(user, first_day)
    _, end = _local_day_bounds(user, today)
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
    alerts = await _budget_alerts(session, user)
    label = {"today": "Today", "week": "This week", "month": "This month"}[period]
    summary = f"{label} you spent {_money(total)}."
    if top:
        summary += " Top: " + ", ".join(f"{c['category']} {_money(c['amount'])}" for c in top)
    if alerts:
        summary += ". Budgets near/over limit: " + ", ".join(
            f"{a['category']} {a['percentage_used']}%" for a in alerts
        )
    return {"summary": summary, "total": total, "top_categories": top, "budget_alerts": alerts}


# ---------------------------------------------------------------------------
# Post-call webhook
# ---------------------------------------------------------------------------


def _transcript_messages(transcript: str) -> list[tuple[str, str]]:
    """Bolna transcripts are 'assistant: …\\nuser: …' lines. Continuation
    lines without a role prefix belong to the previous turn."""
    turns: list[tuple[str, str]] = []
    for line in transcript.splitlines():
        line = line.strip()
        if not line:
            continue
        role, sep, text = line.partition(":")
        role = role.strip().lower()
        if sep and role in ("assistant", "user"):
            turns.append((role, text.strip()))
        elif turns:
            turns[-1] = (turns[-1][0], f"{turns[-1][1]} {line}")
    return [(r, t) for r, t in turns if t]


async def _find_call_for_payload(
    session: AsyncSession, payload: dict[str, Any]
) -> VoiceCall | None:
    execution_id = payload.get("id") or payload.get("execution_id")
    if execution_id:
        found = (
            await session.execute(
                select(VoiceCall).where(VoiceCall.bolna_execution_id == str(execution_id))
            )
        ).scalar_one_or_none()
        if found:
            return found
    # The webhook can beat our own dial() commit of bolna_execution_id;
    # fall back to the id we planted in user_data.
    context = payload.get("context_details") or {}
    recipient = context.get("recipient_data") or payload.get("user_data") or {}
    try:
        return await session.get(VoiceCall, uuid.UUID(str(recipient.get("fivo_call_id"))))
    except ValueError:
        return None


async def ingest_webhook(session: AsyncSession, payload: dict[str, Any]) -> VoiceCall | None:
    """Apply one Bolna execution payload. Idempotent: Bolna posts several
    times per call, and the transcript is copied into the chat only once,
    on the first final payload that carries it."""
    call = await _find_call_for_payload(session, payload)
    if call is None:
        logger.info("bolna webhook for unknown execution %s", payload.get("id"))
        return None

    status = payload.get("status")
    if status:
        call.status = str(status)[:20]
    if payload.get("id") and not call.bolna_execution_id:
        call.bolna_execution_id = str(payload["id"])

    telephony = payload.get("telephony_data") or {}
    if payload.get("conversation_duration") is not None:
        call.duration_seconds = round(float(payload["conversation_duration"]))
    if payload.get("total_cost") is not None:
        call.cost = Decimal(str(payload["total_cost"]))
    if telephony.get("recording_url"):
        call.recording_url = telephony["recording_url"]

    transcript = payload.get("transcript")
    # Bolna fails a web session nobody joined (mic denied, tab closed);
    # to the user that's a cancelled call, not a failed one.
    if (
        call.trigger == "web"
        and call.status in FINAL_STATUSES
        and not payload.get("conversation_duration")
        and not transcript
    ):
        call.status = "canceled"
        call.error = WEB_CALL_NEVER_CONNECTED
    if status in FINAL_STATUSES and transcript and call.transcript is None:
        call.transcript = transcript
        if call.session_id is not None:
            for role, content in _transcript_messages(transcript):
                session.add(ChatMessage(session_id=call.session_id, role=role, content=content))

    await session.flush()
    return call


async def sync_from_bolna(session: AsyncSession, call: VoiceCall) -> VoiceCall:
    """Pull the execution from Bolna for a call we never got a final
    webhook for (tunnel down, deploy mid-call …). Best effort: on any
    Bolna error the row is returned unchanged."""
    if (
        call.bolna_execution_id is None
        and call.status == "pending"
        and datetime.now(UTC) - call.created_at > WEB_CALL_STALE_AFTER
    ):
        call.status = "error"
        call.error = CALL_NEVER_STARTED
        return call
    if call.bolna_execution_id is None or (
        call.status in FINAL_STATUSES and call.transcript is not None
    ):
        return call
    try:
        payload = await bolna_client.get_execution(call.bolna_execution_id)
    except bolna_client.BolnaError as exc:
        logger.info("bolna sync skipped for call %s: %s", call.id, exc)
        return call
    await ingest_webhook(session, payload)
    if (
        call.trigger == "web"
        and call.status not in FINAL_STATUSES
        and datetime.now(UTC) - call.created_at > WEB_CALL_STALE_AFTER
    ):
        call.status = "canceled"
        call.error = WEB_CALL_NEVER_CONNECTED
    return call


def transcript_turns(call: VoiceCall) -> list[dict[str, str]]:
    return [{"role": r, "text": t} for r, t in _transcript_messages(call.transcript or "")]


async def get_call(session: AsyncSession, user_id: uuid.UUID, call_id: uuid.UUID) -> VoiceCall:
    call = await session.get(VoiceCall, call_id)
    if call is None or call.user_id != user_id:
        raise CallToolError("Call not found")
    return call


async def call_transactions(session: AsyncSession, call: VoiceCall) -> list[Transaction]:
    return list(
        (
            await session.execute(
                select(Transaction)
                .where(Transaction.voice_call_id == call.id)
                .order_by(Transaction.created_at)
            )
        )
        .scalars()
        .all()
    )


async def expense_totals(
    session: AsyncSession, call_ids: list[uuid.UUID]
) -> dict[uuid.UUID, tuple[int, Decimal]]:
    """Per call: how many transactions it saved, and their expense total."""
    if not call_ids:
        return {}
    rows = (
        await session.execute(
            select(
                Transaction.voice_call_id,
                func.count(),
                func.coalesce(
                    func.sum(Transaction.amount).filter(Transaction.transaction_type == "expense"),
                    0,
                ),
            )
            .where(Transaction.voice_call_id.in_(call_ids))
            .group_by(Transaction.voice_call_id)
        )
    ).all()
    return {cid: (int(n), Decimal(total)) for cid, n, total in rows if cid is not None}


async def list_calls(
    session: AsyncSession, user_id: uuid.UUID, limit: int = 20
) -> list[VoiceCall]:
    return list(
        (
            await session.execute(
                select(VoiceCall)
                .where(VoiceCall.user_id == user_id)
                .order_by(desc(VoiceCall.created_at))
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
