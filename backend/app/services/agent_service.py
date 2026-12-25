"""The chat agent: its sessions, messages and drafts, and the chat side of
a turn.

The turn itself runs in the agent core (:mod:`app.agent.core`) with the
chat surface settings (:data:`app.agent.surfaces.CHAT`). This module
resolves the session, stores the user's message, turns the core's events
into SSE, and stores the reply with its tool trace.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import fields
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import core, fact_check, history, surfaces, titles, tool_registry
from app.core.exceptions import NotFoundError
from app.guardrails import rules
from app.models.chat import ChatMessage, ChatSession
from app.models.chat_fact import ChatFact
from app.models.user import User
from app.schemas.agent import AgentMessageProposal, AgentMessageResponse
from app.services import fact_service
from trustdates.read import Line

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Session helpers
# ---------------------------------------------------------------------------


async def create_session(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    title: str | None = None,
) -> ChatSession:
    chat = ChatSession(user_id=user_id, title=title)
    session.add(chat)
    await session.flush()
    await session.refresh(chat)
    return chat


async def list_messages(
    session: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> list[AgentMessageResponse]:
    """The conversation, oldest first; each reply carries the drafts its
    turn made, with their state now."""
    from app.models.agent_proposal import AgentProposal

    await _get_agent_session(session, user_id, session_id)
    rows = (
        (
            await session.execute(
                select(ChatMessage)
                .where(ChatMessage.session_id == session_id)
                .order_by(ChatMessage.created_at)
            )
        )
        .scalars()
        .all()
    )
    drafts = (
        (
            await session.execute(
                select(AgentProposal)
                .where(AgentProposal.session_id == session_id)
                .order_by(AgentProposal.created_at)
            )
        )
        .scalars()
        .all()
    )
    now = datetime.now(UTC)
    by_message: dict[uuid.UUID, list[AgentMessageProposal]] = {}
    for d in drafts:
        if d.message_id is None:
            continue
        expired = d.status == "proposed" and d.expires_at <= now
        by_message.setdefault(d.message_id, []).append(
            AgentMessageProposal(
                id=d.id,
                kind=d.kind,
                payload={**d.payload, "proposal_id": str(d.id)},
                status="expired" if expired else d.status,
            )
        )
    return [
        AgentMessageResponse(
            id=m.id,
            session_id=m.session_id,
            role=m.role,
            content=m.content,
            tool_uses=m.tool_uses,
            tool_results=m.tool_results,
            proposals=_in_drafting_order(by_message.get(m.id, []), m.tool_results),
            created_at=m.created_at,
        )
        for m in rows
    ]


def _in_drafting_order(
    drafts: list[AgentMessageProposal], tool_results: list[dict[str, Any]] | None
) -> list[AgentMessageProposal]:
    """Drafts made in one turn share a timestamp (one database transaction),
    so their order comes from the turn's tool trace."""
    made = [
        str(d["proposal_id"])
        for r in tool_results or []
        for d in tool_registry.drafts_in(r.get("result") or {})
    ]
    return sorted(drafts, key=lambda d: made.index(str(d.id)) if str(d.id) in made else len(made))


async def _first_message(session: AsyncSession, session_id: uuid.UUID) -> str:
    first = (
        await session.execute(
            select(ChatMessage.content)
            .where(ChatMessage.session_id == session_id, ChatMessage.role == "user")
            .order_by(ChatMessage.created_at)
            .limit(1)
        )
    ).scalar()
    return first or ""


async def _get_agent_session(
    session: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> ChatSession:
    from app.models.voice_call import VoiceCall

    result = await session.execute(
        select(ChatSession).where(
            ChatSession.id == session_id,
            ChatSession.user_id == user_id,
            # A call's chat belongs to Calls: not opened or continued here.
            ~exists().where(VoiceCall.user_id == user_id, VoiceCall.session_id == ChatSession.id),
        )
    )
    chat = result.scalar_one_or_none()
    if chat is None:
        raise NotFoundError("Agent session", str(session_id))
    return chat


async def _load_history(session: AsyncSession, session_id: uuid.UUID) -> list[dict[str, Any]]:
    """The conversation as the model sees it, ending with this turn's
    message: recent turns with their tool calls and results, older ones
    with their calls only (app/agent/history.py)."""
    result = await session.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(desc(ChatMessage.created_at))
        .limit(history.LOAD_MESSAGES)
    )
    rows = list(result.scalars().all())
    rows.reverse()
    return history.messages(rows)


async def _user_lines(session: AsyncSession, user: User, session_id: uuid.UUID) -> list[Line]:
    """Everything the user wrote in the conversation, not only the turns
    the model is shown, with the day each was written: a date may copy
    words from earlier, and "kal" from three days ago isn't today's."""
    from app.core import local_time

    tz = await local_time.tz_of(session, user.id)
    result = await session.execute(
        select(ChatMessage.content, ChatMessage.created_at)
        .where(ChatMessage.session_id == session_id, ChatMessage.role == "user")
        .order_by(desc(ChatMessage.created_at))
        .limit(200)
    )
    rows = list(reversed(result.all()))  # oldest first, as the reader searches them
    return [
        Line(text, day=(at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(tz).date())
        for text, at in rows
    ]


# ---------------------------------------------------------------------------
# Run turn
# ---------------------------------------------------------------------------


# How long the end of a turn waits for the fact check, which started with
# the turn and has nearly always answered by then.
FACT_CHECK_WAIT_S = 3.0
# Longer than this, a message that opens like small talk ("no, ...",
# "actually ...") may be a correction, and is checked.
SMALL_TALK_WORDS = 3
_SKIP_TOOLS = frozenset({"remember", "forget"})


async def _start_fact_check(
    session: AsyncSession, user: User, session_id: uuid.UUID, turn: core.Turn
) -> asyncio.Task[fact_check.Found | None]:
    """The fact check on this turn's message, running. A short greeting or
    thanks holds nothing to keep, and a message the rules refuse must never
    become a standing note: both skip the model call. ("No, the BigBasket
    one wasn't food" starts like small talk, so only short ones skip.)"""
    verdict = rules.check(turn.text)
    if verdict is not None and (
        verdict.label != "in_scope"
        or verdict.rule == "empty"
        or (verdict.rule == "small_talk" and len(turn.text.split()) <= SMALL_TALK_WORDS)
    ):
        return asyncio.create_task(_nothing())
    facts = await fact_service.active(session, user.id, session_id)
    task = asyncio.create_task(
        fact_check.check(
            _last_agent_line(turn.history),
            turn.text,
            facts,
            user_id=str(user.id),
            turn_id=uuid.uuid4().hex,
        )
    )
    # Read its exception even when the turn ends before collecting it.
    task.add_done_callback(lambda t: t.cancelled() or t.exception())
    return task


async def _nothing() -> None:
    return None


def _last_agent_line(messages: list[dict[str, Any]]) -> str:
    return next(
        (
            m.get("content") or ""
            for m in reversed(messages)
            if m.get("role") == "assistant" and not m.get("tool_calls") and m.get("content")
        ),
        "",
    )


async def _keep_what_the_check_found(
    session: AsyncSession,
    user: User,
    session_id: uuid.UUID,
    record: core.TurnRecord,
    checking: asyncio.Task[fact_check.Found | None],
    user_text: str,
    agent_line: str,
) -> dict[str, Any] | None:
    """Save the fact check's note, unless the agent kept or dropped a note
    itself this turn (it saw the whole turn; the check saw one message), or
    the guards answered the turn themselves (a refused message is never
    kept)."""
    if record.guard_action != "release" or record.proposal_ids or _ran_ok(record, _SKIP_TOOLS):
        # A turn that drafted a change, or ran a write: the note would
        # restate a change the user may still cancel.
        checking.cancel()
        return None
    # asyncio.wait, not wait_for: a cancel from outside (the client left)
    # still ends the turn; only the check's own slowness is let go.
    done, _ = await asyncio.wait({checking}, timeout=FACT_CHECK_WAIT_S)
    if not done:
        checking.cancel()
        return None
    try:
        found = checking.result()
    except Exception:  # noqa: BLE001 — a missed note never fails the turn
        logger.warning("fact check failed", exc_info=True)
        return None
    if found is None:
        return None
    replaces = (
        await fact_service.find(session, user.id, found.replaces, session_id)
        if found.replaces
        else None
    )
    fact = await fact_service.add(
        session,
        user.id,
        session_id,
        kind=found.kind,
        text=found.text,
        source="check",
        every_chat=found.every_chat and fact_service.says_every_chat(user_text, agent_line),
        replaces=replaces,
    )
    return fact_view(fact)


def _ran_ok(record: core.TurnRecord, names: frozenset[str]) -> bool:
    """A tool in ``names``, or any write, succeeded this turn. A failed
    remember (a wrong id) doesn't count: the check still saves the note."""
    ok = {r.get("tool_use_id") for r in record.tool_results if r.get("ok")}
    for u in record.tool_uses:
        if u.get("tool_use_id") not in ok:
            continue
        spec = tool_registry.REGISTRY.get(u.get("name") or "")
        if u.get("name") in names or (spec is not None and spec.writes):
            return True
    return False


async def list_facts(
    session: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> list[dict[str, Any]]:
    await _get_agent_session(session, user_id, session_id)
    # All of them: the prompt holds the newest 30, the list shows every one.
    facts = await fact_service.active(session, user_id, session_id, limit=500)
    return [fact_view(f) for f in facts]


async def forget_fact(session: AsyncSession, user_id: uuid.UUID, fact_id: uuid.UUID) -> None:
    fact = await fact_service.find(session, user_id, str(fact_id))
    if fact is None:
        raise NotFoundError("Note", str(fact_id))
    await fact_service.drop(session, fact)


def fact_view(fact: ChatFact) -> dict[str, Any]:
    return {
        "id": str(fact.id),
        "kind": fact.kind,
        "text": fact.text,
        "every_chat": fact.session_id is None,
        "created_at": fact.created_at.isoformat() if fact.created_at else None,
    }


def _sse(event: str, data: dict[str, Any]) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()


async def run_turn(
    session: AsyncSession,
    user: User,
    *,
    session_id: uuid.UUID | None,
    user_text: str,
) -> AsyncIterator[bytes]:
    """Stream SSE events for one user turn.

    Yields wire-format ``event: foo\\ndata: {...}\\n\\n`` chunks. Caller
    forwards them via :class:`StreamingResponse`.
    """
    if session_id is None:
        chat = await create_session(session, user.id, title=_derive_title(user_text))
    else:
        chat = await _get_agent_session(session, user.id, session_id)
        if chat.title is None:
            chat.title = _derive_title(user_text)
        # The session list is ordered by this: the conversation used last
        # comes first.
        chat.updated_at = datetime.now(UTC)
        await session.flush()

    # Persist user message + commit so subsequent reads see it.
    user_msg = ChatMessage(session_id=chat.id, role="user", content=user_text.strip())
    session.add(user_msg)
    await session.flush()

    # Reserve an assistant message id we can echo on `message.created`.
    assistant_msg_id = uuid.uuid4()
    yield _sse(
        "message.created",
        {"message_id": str(assistant_msg_id), "session_id": str(chat.id)},
    )
    await session.commit()

    turn = core.Turn(
        user=user,
        text=user_text,
        history=await _load_history(session, chat.id),
        session_id=chat.id,
        said=await _user_lines(session, user, chat.id),
    )
    # Started now, beside the turn, so it adds no wait; read at the end.
    checking = await _start_fact_check(session, user, chat.id, turn)
    try:
        record: core.TurnRecord | None = None
        # Whatever goes wrong turning events into SSE, the stream still ends
        # with an error event rather than being cut off.
        async with aclosing(core.run_turn(session, surfaces.CHAT, turn)) as events:
            try:
                async for event in events:
                    match event:
                        case core.TextDelta(delta=delta):
                            yield _sse("text.delta", {"delta": delta})
                        case core.ToolStart():
                            yield _sse("tool.start", _fields(event))
                        case core.ToolResult():
                            yield _sse("tool.result", _fields(event))
                        case core.ProposalMade():
                            data = _fields(event)
                            yield _sse("card.proposal", data)
                            # The Workspace pane on web mirrors the active
                            # proposal under its own event.
                            yield _sse("workspace.update", data)
                        case core.TurnError():
                            yield _sse("error", _fields(event))
                            return
                        case core.TurnDone(record=done):
                            record = done
            except Exception:  # noqa: BLE001 — never cut the stream off without a word
                logger.exception("agent turn: event could not be sent")
                record = None
        if record is None:
            yield _sse("error", _INTERNAL_ERROR)
            return

        kept = await _keep_what_the_check_found(
            session, user, chat.id, record, checking, user_text, _last_agent_line(turn.history)
        )
        if kept is not None:
            yield _sse("fact.kept", kept)

        # Persist assistant message with the tool trace.
        assistant_msg = ChatMessage(
            id=assistant_msg_id,
            session_id=chat.id,
            role="assistant",
            content=record.text,
            tool_uses=record.tool_uses or None,
            tool_results=record.tool_results or None,
        )
        session.add(assistant_msg)
        await session.flush()

        # Back-fill message_id on every proposal created mid-turn.
        for proposal_id in record.proposal_ids:
            await _attach_message_to_proposal(session, uuid.UUID(proposal_id), assistant_msg_id)

        await session.commit()

        if (
            record.guard_action == "release"
            and not chat.title_set_by_user
            and chat.title == _derive_title(await _first_message(session, chat.id))
        ):
            # The first reply from the model in a chat still titled with
            # its cut first message (a refused message is never sent off
            # for a title, and the next real turn gets one): a short title,
            # written in the background (D5.6).
            titles.start(chat.id, user.id, user_text.strip(), record.text)

        yield _sse("done", {"message_id": str(assistant_msg_id)})
    finally:
        # An error, a scripted reply or a client that left: the check
        # never outlives the turn.
        if not checking.done():
            checking.cancel()


async def _attach_message_to_proposal(
    session: AsyncSession,
    proposal_id: uuid.UUID,
    message_id: uuid.UUID,
) -> None:
    """Back-fill agent_proposals.message_id once the assistant message
    row exists. Best-effort: a missing/foreign row is a no-op."""
    from app.models.agent_proposal import AgentProposal

    result = await session.execute(select(AgentProposal).where(AgentProposal.id == proposal_id))
    proposal = result.scalar_one_or_none()
    if proposal is None:
        return
    proposal.message_id = message_id
    await session.flush()


# ---------------------------------------------------------------------------
# Proposal commit / cancel
# ---------------------------------------------------------------------------


async def commit_proposal(
    session: AsyncSession,
    user_id: uuid.UUID,
    proposal_id: uuid.UUID,
    *,
    edits: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the real service mutation behind a proposal.

    Validates ownership, status == 'proposed', and not-expired. Applies
    user `edits` over the persisted payload, dispatches by `kind`, flips
    status to 'committed', stores `result_id` + `committed_at`.

    Returns: ``{proposal, resource}`` where ``resource`` is the persisted
    service response (e.g. RecurringResponse dict).
    """
    from app.models.agent_proposal import AgentProposal

    result = await session.execute(
        select(AgentProposal).where(
            AgentProposal.id == proposal_id,
            AgentProposal.user_id == user_id,
        )
    )
    proposal = result.scalar_one_or_none()
    if proposal is None:
        raise NotFoundError("Agent proposal", str(proposal_id))

    if proposal.status != "proposed":
        raise ValueError(f"Proposal status is '{proposal.status}', cannot commit")

    now = datetime.now(UTC)
    if proposal.expires_at <= now:
        proposal.status = "expired"
        await session.flush()
        await session.commit()
        raise ValueError(f"Proposal expired at {proposal.expires_at.isoformat()}")

    # User edits override the agent's draft. Keys not in the original
    # payload are ignored (defence against random client-side fields).
    payload = dict(proposal.payload)
    if edits:
        for k, v in edits.items():
            if k in payload:
                payload[k] = v

    # Second-generation write tools reuse an existing `kind` and
    # discriminate with payload["op"], because `kind` is pinned by a CHECK
    # constraint on the table. Older payloads predate the field; they were
    # all creates.
    op = str(payload.get("op", "create"))

    if proposal.kind == "recurring":
        resource = await _commit_recurring(session, user_id, payload, op)
        proposal.result_id = uuid.UUID(resource["id"])
    elif proposal.kind == "distribute":
        resource = await _commit_distribute(session, user_id, payload, op)
        proposal.result_id = uuid.UUID(resource["id"])
    elif proposal.kind == "audit":
        resource = await _commit_audit(session, user_id, payload)
        # Audit is a batch op — no single result_id makes sense.
    elif proposal.kind == "transaction":
        resource = await _commit_transaction(session, user_id, payload, op)
        # A delete leaves nothing to point at.
        if resource.get("id"):
            proposal.result_id = uuid.UUID(resource["id"])
    elif proposal.kind == "budget":
        resource = await _commit_budget(session, user_id, payload)
        proposal.result_id = uuid.UUID(resource["id"])
    else:
        raise ValueError(f"Unsupported proposal kind: {proposal.kind!r}")

    # The draft now reads as what was saved, edits included: the card in
    # the history and the agent's "what did I just add?" both use it.
    proposal.payload = payload
    proposal.status = "committed"
    proposal.committed_at = now
    await session.flush()
    await session.commit()
    return {
        "proposal": _serialize_proposal(proposal),
        "resource": resource,
    }


async def list_recent_actions(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Recent committed agent proposals — feeds the Hub's RecentActions list.

    Limited to committed status (cancelled / expired aren't 'actions' the
    user took). Sorted by committed_at desc.
    """
    from app.models.agent_proposal import AgentProposal

    stmt = (
        select(AgentProposal)
        .where(
            AgentProposal.user_id == user_id,
            AgentProposal.status == "committed",
        )
        .order_by(desc(AgentProposal.committed_at))
        .limit(limit)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [
        {
            "id": str(p.id),
            "kind": p.kind,
            "payload": p.payload,
            "result_id": str(p.result_id) if p.result_id else None,
            "committed_at": (p.committed_at.isoformat() if p.committed_at else None),
        }
        for p in rows
    ]


async def expire_stale_proposals(
    session: AsyncSession,
    *,
    now: datetime | None = None,
) -> int:
    """Flip status='proposed' → 'expired' for any row past expires_at.
    Returns the number of rows flipped. Called nightly by Celery beat."""
    from sqlalchemy import update as sql_update

    from app.models.agent_proposal import AgentProposal

    ts = now or datetime.now(UTC)
    stmt = (
        sql_update(AgentProposal)
        .where(
            AgentProposal.status == "proposed",
            AgentProposal.expires_at < ts,
        )
        .values(status="expired")
        .returning(AgentProposal.id)
    )
    result = await session.execute(stmt)
    expired_ids = list(result.scalars().all())
    await session.commit()
    return len(expired_ids)


async def cancel_proposal(
    session: AsyncSession,
    user_id: uuid.UUID,
    proposal_id: uuid.UUID,
) -> dict[str, Any]:
    """Flip status: proposed → cancelled. Idempotent on already-cancelled."""
    from app.models.agent_proposal import AgentProposal

    result = await session.execute(
        select(AgentProposal).where(
            AgentProposal.id == proposal_id,
            AgentProposal.user_id == user_id,
        )
    )
    proposal = result.scalar_one_or_none()
    if proposal is None:
        raise NotFoundError("Agent proposal", str(proposal_id))
    if proposal.status == "cancelled":
        return {"proposal": _serialize_proposal(proposal)}
    if proposal.status != "proposed":
        raise ValueError(f"Proposal status is '{proposal.status}', cannot cancel")
    proposal.status = "cancelled"
    await session.flush()
    await session.commit()
    return {"proposal": _serialize_proposal(proposal)}


async def _commit_transaction(
    session: AsyncSession,
    user_id: uuid.UUID,
    payload: dict[str, Any],
    op: str = "create",
) -> dict[str, Any]:
    """Dispatch a kind='transaction' payload into transaction_service.

    Mirrors the voice-commit path so the UX is consistent — both end up
    in the same DB shape via the same service. User edits from the
    <TransactionConfirm> card are merged into the payload before this is
    called (see commit_proposal above).
    """
    from datetime import datetime as _dt

    from app.schemas.transaction import (
        PaymentMethod,
        TransactionCreate,
        TransactionType,
    )
    from app.services import transaction_service

    if op == "update":
        return await _commit_transaction_update(session, user_id, payload)
    if op == "delete":
        txn_id = uuid.UUID(payload["transaction_id"])
        await transaction_service.delete_transaction(session, user_id, txn_id)
        return {
            "id": None,
            "deleted_transaction_id": str(txn_id),
            "merchant_name": payload.get("merchant_name"),
        }
    if op != "create":
        raise ValueError(f"Unsupported transaction proposal op: {op!r}")

    occurred_raw = payload.get("occurred_at")
    if isinstance(occurred_raw, str):
        occurred = _dt.fromisoformat(occurred_raw)
    else:
        occurred = datetime.now(UTC)

    try:
        ttype = TransactionType(payload.get("transaction_type", "expense"))
    except ValueError:
        ttype = TransactionType.EXPENSE
    try:
        pmeth = PaymentMethod(payload.get("payment_method", "card"))
    except ValueError:
        pmeth = PaymentMethod.CARD

    txn_data = TransactionCreate(
        account_id=uuid.UUID(payload["account_id"]),
        category_id=(uuid.UUID(payload["category_id"]) if payload.get("category_id") else None),
        merchant_name=payload["merchant_name"],
        amount=Decimal(str(payload["amount"])),
        transaction_type=ttype,
        payment_method=pmeth,
        description=payload.get("description"),
        occurred_at=occurred,
    )
    txn = await transaction_service.create_transaction(session, user_id, txn_data)

    # A draft made with a spread ("add my laptop, spread over 12 months")
    # saves both in the one transaction. Everything is taken from what was
    # saved, the card's edits included: the amount is spread as edited, a
    # spread with no month named starts in the month the saved date falls
    # in, and one whose type was changed to income is not spread at all
    # (only an expense can be). The schedule in the payload is only what
    # the card showed.
    plan = payload.get("distribution")
    if plan and ttype is TransactionType.EXPENSE:
        from datetime import date as _date

        from app.core import local_time
        from app.schemas.transaction import TransactionDistributionRequest
        from app.services import distribution_service

        if plan.get("follows_date"):
            tz = await local_time.tz_of(session, user_id)
            start_month = occurred.astimezone(tz).date()
        else:
            start_month = _date.fromisoformat(str(plan["start_month"]))
        await distribution_service.set_distribution(
            session,
            user_id,
            txn.id,
            TransactionDistributionRequest(start_month=start_month, months=int(plan["months"])),
        )
        txn = await transaction_service.get_transaction(session, user_id, txn.id)

    # The payload is kept as the record of what was saved (the card in the
    # history, the agent's notes, a call's "Saved: ..."), so its spread must
    # be the saved one: gone when none was made, and with the months and
    # amounts as they were actually written.
    saved_spread = txn.distribution
    if plan and saved_spread is None:
        del payload["distribution"]
    elif plan and saved_spread is not None:
        payload["distribution"] = {
            "months": saved_spread.months,
            "follows_date": bool(plan.get("follows_date")),
            "start_month": saved_spread.start_month.isoformat(),
            "per_month": str(saved_spread.allocations[0].amount),
            "schedule": [
                {"period_start": a.period_start.isoformat(), "amount": str(a.amount)}
                for a in saved_spread.allocations
            ],
        }
    return txn.model_dump(mode="json")


async def _commit_transaction_update(
    session: AsyncSession,
    user_id: uuid.UUID,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Apply an op='update' transaction payload.

    Only the fields the proposal flagged in ``changed_fields`` are sent to
    the service. Every other key in the payload is context the card
    rendered, not an intended edit — patching all of them would rewrite
    fields the user never touched.
    """
    from app.schemas.transaction import TransactionUpdate
    from app.services import transaction_service

    txn_id = uuid.UUID(payload["transaction_id"])
    changed = set(payload.get("changed_fields") or [])
    # The card lets the user edit any visible field, so treat anything
    # that now differs from the pre-edit snapshot as changed too.
    previous = payload.get("previous") or {}
    for form_field, payload_key in (
        ("merchant", "merchant_name"),
        ("amount", "amount"),
        ("transaction_type", "transaction_type"),
        ("payment_method", "payment_method"),
        ("description", "description"),
    ):
        if payload_key in previous and payload.get(payload_key) != previous[payload_key]:
            changed.add(form_field)

    patch: dict[str, Any] = {}
    if "merchant" in changed:
        patch["merchant_name"] = payload["merchant_name"]
    if "amount" in changed:
        patch["amount"] = Decimal(str(payload["amount"]))
    if "transaction_type" in changed:
        patch["transaction_type"] = payload["transaction_type"]
    if "payment_method" in changed:
        patch["payment_method"] = payload["payment_method"]
    if "description" in changed:
        patch["description"] = payload.get("description")
    if "category" in changed and payload.get("category_id"):
        patch["category_id"] = uuid.UUID(payload["category_id"])

    if not patch:
        raise ValueError("Transaction update proposal has no fields to apply")

    txn = await transaction_service.update_transaction(
        session, user_id, txn_id, TransactionUpdate(**patch)
    )
    return txn.model_dump(mode="json")


async def _commit_budget(
    session: AsyncSession,
    user_id: uuid.UUID,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """A kind='budget' payload: a new budget, or a new amount for the one
    the category already has (budget_service.set_budget does either)."""
    from datetime import date as _date

    from app.schemas.budget import BudgetPeriod
    from app.services import budget_service

    sd = payload["start_date"]
    if isinstance(sd, str):
        sd = _date.fromisoformat(sd)
    category_id = payload.get("category_id")

    budget = await budget_service.set_budget(
        session,
        user_id,
        category_id=uuid.UUID(category_id) if category_id else None,
        amount=str(payload["amount"]).strip(),
        period=BudgetPeriod(payload.get("period", "monthly")).value,
        start_date=sd,
    )
    return budget.model_dump(mode="json")


async def _commit_audit(
    session: AsyncSession,
    user_id: uuid.UUID,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Dispatch a kind='audit' batch into recurring_service pause or delete.

    The card UI lets the user uncheck items they want to keep, so the
    final ids list may be a strict subset of the original payload.
    """
    from app.schemas.recurring import RecurringUpdate
    from app.services import recurring_service

    action = payload.get("action", "pause")
    ids = [uuid.UUID(rid) for rid in payload.get("recurring_ids", [])]
    if not ids:
        raise ValueError("Audit payload has no recurring_ids to act on")

    affected: list[str] = []
    if action == "pause":
        for rid in ids:
            await recurring_service.update_recurring(
                session, user_id, rid, RecurringUpdate(is_active=False)
            )
            affected.append(str(rid))
    elif action == "cancel":
        for rid in ids:
            await recurring_service.delete_recurring(session, user_id, rid)
            affected.append(str(rid))
    else:
        raise ValueError(f"Unsupported audit action: {action!r}")
    return {"action": action, "affected": affected, "count": len(affected)}


async def _commit_distribute(
    session: AsyncSession,
    user_id: uuid.UUID,
    payload: dict[str, Any],
    op: str = "set",
) -> dict[str, Any]:
    """Dispatch a kind='distribute' payload into distribution_service.

    Allocations themselves are derived server-side from (months, start_month);
    the schedule we surfaced in the card is informational, not load-bearing.
    """
    from datetime import date as _date

    from app.schemas.transaction import TransactionDistributionRequest
    from app.services import distribution_service, transaction_service

    txn_id_raw = uuid.UUID(payload["transaction_id"])
    if op == "clear":
        await distribution_service.clear_distribution(session, user_id, txn_id_raw)
        txn_response = await transaction_service.get_transaction(session, user_id, txn_id_raw)
        return txn_response.model_dump(mode="json")
    if op != "set":
        raise ValueError(f"Unsupported distribute proposal op: {op!r}")

    sm = payload["start_month"]
    if isinstance(sm, str):
        sm = _date.fromisoformat(sm)

    req = TransactionDistributionRequest(
        start_month=sm,
        months=int(payload["months"]),
    )
    txn_id = uuid.UUID(payload["transaction_id"])
    await distribution_service.set_distribution(session, user_id, txn_id, req)
    # Return the full transaction response for the UI.
    txn_response = await transaction_service.get_transaction(session, user_id, txn_id)
    return txn_response.model_dump(mode="json")


async def _commit_recurring(
    session: AsyncSession,
    user_id: uuid.UUID,
    payload: dict[str, Any],
    op: str = "create",
) -> dict[str, Any]:
    """Dispatch a kind='recurring' payload into recurring_service."""
    from datetime import date as _date

    from app.schemas.recurring import RecurringCreate
    from app.services import recurring_service

    if op == "update":
        return await _commit_recurring_update(session, user_id, payload)
    if op != "create":
        raise ValueError(f"Unsupported recurring proposal op: {op!r}")

    sd = payload["start_date"]
    if isinstance(sd, str):
        sd = _date.fromisoformat(sd)

    rule_data = RecurringCreate(
        account_id=uuid.UUID(payload["account_id"]),
        category_id=(uuid.UUID(payload["category_id"]) if payload.get("category_id") else None),
        merchant_name=payload["merchant_name"],
        amount=Decimal(str(payload["amount"])),
        transaction_type=payload["transaction_type"],
        payment_method=payload.get("payment_method", "card"),
        description=payload.get("description"),
        frequency=payload["frequency"],
        interval=int(payload.get("interval", 1)),
        start_date=sd,
    )
    rule, _first_txn = await recurring_service.create_recurring(session, user_id, rule_data)
    return rule.model_dump(mode="json")


async def _commit_recurring_update(
    session: AsyncSession,
    user_id: uuid.UUID,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Apply an op='update' recurring payload — same changed-fields
    discipline as the transaction update path."""
    from app.schemas.recurring import RecurringUpdate
    from app.services import recurring_service

    rule_id = uuid.UUID(payload["recurring_id"])
    changed = set(payload.get("changed_fields") or [])
    previous = payload.get("previous") or {}
    for field in ("amount", "frequency", "interval", "description"):
        if field in previous and payload.get(field) != previous[field]:
            changed.add(field)

    patch: dict[str, Any] = {}
    if "amount" in changed:
        patch["amount"] = Decimal(str(payload["amount"]))
    if "frequency" in changed:
        patch["frequency"] = payload["frequency"]
    if "interval" in changed:
        patch["interval"] = int(payload["interval"])
    if "description" in changed:
        patch["description"] = payload.get("description")
    if "category" in changed and payload.get("category_id"):
        patch["category_id"] = uuid.UUID(payload["category_id"])

    if not patch:
        raise ValueError("Recurring update proposal has no fields to apply")

    rule = await recurring_service.update_recurring(
        session, user_id, rule_id, RecurringUpdate(**patch)
    )
    return rule.model_dump(mode="json")


def _serialize_proposal(p: Any) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "session_id": str(p.session_id),
        "message_id": str(p.message_id) if p.message_id else None,
        "kind": p.kind,
        "payload": p.payload,
        "status": p.status,
        "result_id": str(p.result_id) if p.result_id else None,
        "committed_at": p.committed_at.isoformat() if p.committed_at else None,
        "expires_at": p.expires_at.isoformat(),
        "created_at": p.created_at.isoformat(),
    }


_INTERNAL_ERROR = {
    "code": "internal",
    "message": "Something went wrong. Please try again.",
    "retriable": True,
}


def _fields(event: Any) -> dict[str, Any]:
    """An event's fields as a dict, without copying the data inside."""
    return {f.name: getattr(event, f.name) for f in fields(event)}


def _derive_title(user_text: str) -> str:
    """First-line truncated to 80 chars — used as the session title."""
    first = user_text.strip().splitlines()[0] if user_text.strip() else "New chat"
    return first[:80]
