"""Agent run-turn service.

Pipeline:
  1. resolve session (create if missing) + persist the user message.
  2. build one system prompt: rules, USER CONTEXT and a THIS MONTH snapshot
     that answers the commonest questions without a tool call.
  3. pick the tools to offer (tool_routing: the two most-used tools, the
     groups the message points at, and ``search_tools`` to find any other
     tool mid-turn).
  4. tool loop (native tool calling, up to 5 rounds): stream a round; its
     text goes straight out as text.delta, its tool calls run in parallel
     with tool.start / tool.result events and feed the next round. A round
     with no tool calls is the reply, so there is no separate reply pass.
     A propose_* result surfaces its confirmation card at once.
  5. persist assistant message (content + tool_uses + tool_results),
     emit done.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import gateway
from app.agent import groq_client, tool_registry, tool_routing, write_guard
from app.agent.system_prompt import UserContext, agent_prompt
from app.agent.tool_schemas import tool_definitions
from app.config import settings
from app.core import llm_usage
from app.core.exceptions import NotFoundError
from app.models.chat import ChatMessage, ChatSession
from app.models.user import User
from app.services import analytics_service

logger = logging.getLogger(__name__)

# From settings so a provider retiring a model is a config change, not a
# code change. The fallback has its own Groq token bucket.
PRIMARY_MODEL = settings.groq_chat_model
FALLBACK_MODEL = settings.groq_reply_model

MAX_TOOL_ROUNDS = 5
MAX_HISTORY_TURNS = 12

# Stands in for the reply when its stream fails after a card was proposed.
PROPOSAL_FALLBACK_REPLY = "Here's the draft. Check it and save when it looks right."

# Sent (not stored) before the last allowed round.
ANSWER_NOW = {
    "role": "user",
    "content": "(Answer now from the results above. Don't call more tools.)",
}
ROUNDS_EXHAUSTED_REPLY = (
    "I looked through a lot and couldn't pin that down. Could you ask it more specifically?"
)

# Added to a propose_* result before the model reads it.
DRAFT_NOTE = (
    "This is a draft on a confirmation card on screen, NOT saved yet: describe "
    "it as a draft to review and save, not as done."
)

_STEP_LABELS = {
    "list_transactions": "Looking up transactions",
    "get_transaction": "Opening the transaction",
    "monthly_summary": "Totting up the month",
    "category_breakdown": "Breaking down by category",
    "spending_trend": "Checking the trend",
    "search_merchants": "Finding the merchant",
    "list_categories": "Checking categories",
    "list_budgets": "Checking budgets",
    "budget_contributions": "Checking what's in the budget",
    "list_recurring": "Checking recurring payments",
    "list_accounts": "Checking accounts",
    "list_insights": "Reading insights",
    "prepare_export": "Preparing the export",
}


# ---------------------------------------------------------------------------
# Session helpers
# ---------------------------------------------------------------------------


async def create_session(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    title: str | None = None,
) -> ChatSession:
    chat = ChatSession(user_id=user_id, title=title, kind="agent")
    session.add(chat)
    await session.flush()
    await session.refresh(chat)
    return chat


async def list_agent_sessions(session: AsyncSession, user_id: uuid.UUID) -> list[ChatSession]:
    result = await session.execute(
        select(ChatSession)
        .where(ChatSession.user_id == user_id, ChatSession.kind == "agent")
        .order_by(desc(ChatSession.updated_at))
    )
    return list(result.scalars().all())


async def list_messages(
    session: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> list[ChatMessage]:
    await _get_agent_session(session, user_id, session_id)
    result = await session.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at)
    )
    return list(result.scalars().all())


async def _get_agent_session(
    session: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> ChatSession:
    result = await session.execute(
        select(ChatSession).where(
            ChatSession.id == session_id,
            ChatSession.user_id == user_id,
            ChatSession.kind == "agent",
        )
    )
    chat = result.scalar_one_or_none()
    if chat is None:
        raise NotFoundError("Agent session", str(session_id))
    return chat


async def _load_history(session: AsyncSession, session_id: uuid.UUID) -> list[dict[str, str]]:
    """Last N turns flattened as role/content. Tool traces stay out of the
    planner's history for now — they bloat tokens and the *next* turn rarely
    needs the previous turn's tools verbatim. P8 can wire them in if needed."""
    result = await session.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(desc(ChatMessage.created_at))
        .limit(MAX_HISTORY_TURNS)
    )
    rows = list(result.scalars().all())
    rows.reverse()
    return [{"role": m.role, "content": m.content} for m in rows]


# ---------------------------------------------------------------------------
# Run turn
# ---------------------------------------------------------------------------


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
    # Resolve / create session
    if session_id is None:
        chat = await create_session(session, user.id, title=_derive_title(user_text))
    else:
        chat = await _get_agent_session(session, user.id, session_id)
        if chat.title is None:
            chat.title = _derive_title(user_text)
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

    # Build the prompt. UserContext is per-turn (today changes daily).
    # Today is the user's own date: in UTC, "today" is still yesterday for
    # someone in India until 5:30 am.
    from app.services.voice_call_service import local_now  # imports this module

    ctx = UserContext(
        first_name=user.first_name,
        preferred_currency=user.preferred_currency,
        today=local_now(user).date(),
    )
    history = await _load_history(session, chat.id)
    snapshot = await _month_snapshot(session, user.id, ctx.today)
    previous_user_text = next(
        (m["content"] for m in reversed(history[:-1]) if m["role"] == "user"), ""
    )
    tool_names = tool_routing.select_tools(user_text, previous_user_text)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": agent_prompt(ctx, snapshot)},
        *history,
    ]

    tool_uses: list[dict[str, Any]] = []
    tool_results: list[dict[str, Any]] = []
    final_proposal: dict[str, Any] | None = None
    pieces: list[str] = []
    model = PRIMARY_MODEL
    # Gateway path: the target that answered first is tried first for the
    # rest of the turn, so one turn tends to stay on one model.
    turn_id = uuid.uuid4().hex
    prefer: str | None = None
    # Write safety: on a turn that asks for a change, hold the reply back
    # until it's checked against what was actually drafted.
    guard_writes = write_guard.wants_change(user_text)
    nudged = False

    try:
        try:
            # Native tool calling: each round streams the model's text and
            # returns any tool calls; a round without tool calls is the
            # reply. The extra last round asks for an answer, so a turn
            # that used up its rounds still ends with one. (Not via
            # tool_choice "none": gpt-oss on Groq calls a tool anyway and
            # the 400 still spends the tokens.)
            for round_idx in range(MAX_TOOL_ROUNDS + 1):
                last_round = round_idx == MAX_TOOL_ROUNDS
                sent = [*messages, ANSWER_NOW] if last_round else messages
                hold = guard_writes and final_proposal is None
                round_text: list[str] = []
                calls: list[dict[str, str]] = []
                resampled = False
                while True:
                    if hold:
                        round_text = []  # nothing was shown: a retry starts clean
                    try:
                        if settings.gateway_enabled:
                            last_user = next(
                                (m["content"] for m in reversed(sent) if m.get("role") == "user"),
                                "",
                            )
                            req = gateway.Request(
                                route="chat.agent",
                                messages=sent,
                                tools=_tools_for(tool_names),
                                stream=True,
                                temperature=0.2,
                                user_id=str(user.id),
                                surface="chat",
                                turn_id=turn_id,
                                prefer=prefer,
                                failover_after_text=hold,
                            )
                            events = gateway.stream(req, stub_text=f"[dev-stub] {last_user}")
                        else:
                            events = groq_client.stream_round(
                                sent, tools=_tools_for(tool_names), model=model
                            )
                        async for kind, value in events:
                            if kind == "text":
                                round_text.append(value)
                                if not hold:
                                    yield _sse("text.delta", {"delta": value})
                            elif kind == "reset":
                                round_text = []  # held text from a target that failed
                            elif kind == "tool_calls":
                                calls = value
                            elif kind == "done" and value.target != "stub":
                                prefer = value.target
                        break
                    except gateway.RateLimited:
                        # Legacy path: each Groq model has its own token
                        # bucket, so finish the turn on the other one. The
                        # gateway has already tried every target.
                        if (
                            settings.gateway_enabled
                            or (round_text and not hold)
                            or model == FALLBACK_MODEL
                        ):
                            raise
                        logger.warning("groq limit on %s; switching to %s", model, FALLBACK_MODEL)
                        model = FALLBACK_MODEL
                    except gateway.ToolUseRejected as exc:
                        if round_text and not hold:
                            raise
                        if exc.call is not None:
                            # Groq refused the call against its schema; the
                            # tool's own args model decides instead.
                            calls = [exc.call]
                            break
                        # Unreadable call: a fresh sample usually works.
                        if resampled:
                            raise
                        resampled = True
                        logger.warning("groq tool_use_failed; resampling the round")
                text = "".join(round_text)
                if hold and not calls and write_guard.claims_change(text):
                    # Claimed a change with no draft behind it.
                    logger.warning("agent claimed a change with no draft (model %s)", model)
                    if not nudged and not last_round:
                        nudged = True
                        messages.append({"role": "assistant", "content": text})
                        messages.append(write_guard.NUDGE)
                        continue
                    text = write_guard.SAFE_REPLY
                if hold and text:
                    yield _sse("text.delta", {"delta": text})
                if text:
                    pieces.append(text)
                if not calls:
                    break
                if last_round:
                    logger.warning("agent still calling tools after %d rounds", MAX_TOOL_ROUNDS)
                    pieces.append(ROUNDS_EXHAUSTED_REPLY)
                    yield _sse("text.delta", {"delta": ROUNDS_EXHAUSTED_REPLY})
                    break

                for i, call in enumerate(calls):
                    call["id"] = call["id"] or f"call_{round_idx}_{i}"
                messages.append(
                    {
                        "role": "assistant",
                        "content": "".join(round_text),
                        "tool_calls": [
                            {
                                "id": c["id"],
                                "type": "function",
                                "function": {
                                    "name": c["name"],
                                    "arguments": c["arguments"] or "{}",
                                },
                            }
                            for c in calls
                        ],
                    }
                )

                this_round_uses: list[dict[str, Any]] = []
                tasks = []
                for call in calls:
                    name = _tool_name(call["name"])
                    args = _parse_args(call["arguments"])
                    label = _step_label(name)
                    use: dict[str, Any] = {
                        "tool_use_id": call["id"],
                        "name": name,
                        "args": args if args is not None else {},
                        "step_summary": label,
                    }
                    this_round_uses.append(use)
                    if name != tool_routing.SEARCH_TOOLS:
                        yield _sse(
                            "tool.start",
                            {
                                "tool_id": call["id"],
                                "name": name,
                                "args_preview": _preview(use["args"]),
                                "step_summary": label,
                            },
                        )
                    tasks.append(_run_tool(name, args, tool_names, session, user.id, chat.id))
                results = await asyncio.gather(*tasks)

                for use, result in zip(this_round_uses, results, strict=True):
                    if use["name"] != tool_routing.SEARCH_TOOLS:
                        tool_uses.append(use)
                        tool_results.append(
                            {
                                "tool_use_id": use["tool_use_id"],
                                "result": result,
                                "ok": bool(result.get("ok")),
                            }
                        )
                        data = {k: v for k, v in result.items() if k not in {"ok", "summary"}}
                        yield _sse(
                            "tool.result",
                            {
                                "tool_id": use["tool_use_id"],
                                "summary": result.get("summary") or result.get("error") or "Done",
                                "ok": bool(result.get("ok")),
                                "data": data,
                            },
                        )
                    model_view = result
                    if result.get("ok") and result.get("proposal_id"):
                        # The card comes straight from the tool result, so
                        # its proposal_id can't be made up by the model.
                        final_proposal = {
                            "kind": result["kind"],
                            "payload": {**result["payload"], "proposal_id": result["proposal_id"]},
                        }
                        proposal_event = {
                            "proposal_id": result["proposal_id"],
                            "kind": result["kind"],
                            "payload": final_proposal["payload"],
                        }
                        # The card's Save is live the moment it renders,
                        # while the reply may still be streaming. Commit
                        # first so the commit request finds the row.
                        await session.commit()
                        yield _sse("card.proposal", proposal_event)
                        # The Workspace pane on web mirrors the active
                        # proposal under its own event.
                        yield _sse("workspace.update", proposal_event)
                        model_view = {**result, "note": DRAFT_NOTE}
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": use["tool_use_id"],
                            "content": json.dumps(model_view, default=str, separators=(",", ":")),
                        }
                    )
        except gateway.GatewayError:
            # The card is already on screen; failing the turn here would
            # roll back its proposal row and its Save would 404. The card
            # says it all, so a stock line stands in for the reply.
            if final_proposal is None or pieces:
                raise
            logger.warning("reply failed after a proposal; using stock reply")
            pieces.append(PROPOSAL_FALLBACK_REPLY)
            yield _sse("text.delta", {"delta": PROPOSAL_FALLBACK_REPLY})

        final_text = "".join(pieces).strip() or "(no response)"
    except gateway.QuotaExhausted:
        # User-safe message only. Raw upstream body (org ids, billing
        # URLs, etc.) stays in server logs.
        logger.warning("agent turn hit groq daily quota", exc_info=True)
        yield _sse(
            "error",
            {
                "code": "groq_quota_daily",
                "message": "The agent is at its daily limit. Please try again later.",
                "retriable": False,
            },
        )
        return
    except gateway.RateLimited:
        logger.warning("agent turn hit per-minute limits on every model")
        yield _sse(
            "error",
            {
                "code": "groq_rate_limited",
                "message": "The agent is busy right now. Please try again in a minute.",
                "retriable": True,
            },
        )
        return
    except gateway.GatewayError:
        logger.exception("agent turn model failure")
        yield _sse(
            "error",
            {
                "code": "agent_unavailable",
                "message": "Something went wrong while the agent was thinking. Please try again.",
                "retriable": True,
            },
        )
        return
    except Exception:  # noqa: BLE001 — catch-all so we never leak raw stacks
        logger.exception("agent turn unexpected failure")
        yield _sse(
            "error",
            {
                "code": "internal",
                "message": "Something went wrong. Please try again.",
                "retriable": True,
            },
        )
        return

    # Persist assistant message with the tool trace.
    assistant_msg = ChatMessage(
        id=assistant_msg_id,
        session_id=chat.id,
        role="assistant",
        content=final_text,
        tool_uses=tool_uses or None,
        tool_results=tool_results or None,
    )
    session.add(assistant_msg)
    await session.flush()

    # Back-fill message_id on any proposal created mid-turn.
    if final_proposal is not None:
        proposal_id = final_proposal["payload"].get("proposal_id")
        if proposal_id:
            await _attach_message_to_proposal(session, uuid.UUID(proposal_id), assistant_msg_id)

    await session.commit()

    yield _sse("done", {"message_id": str(assistant_msg_id)})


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
    """Dispatch a kind='budget' payload into budget_service.create_budget."""
    from datetime import date as _date

    from app.schemas.budget import BudgetCreate, BudgetPeriod
    from app.services import budget_service

    sd = payload["start_date"]
    if isinstance(sd, str):
        sd = _date.fromisoformat(sd)

    budget = await budget_service.create_budget(
        session,
        user_id,
        BudgetCreate(
            category_id=uuid.UUID(payload["category_id"]),
            amount=Decimal(str(payload["amount"])),
            period=BudgetPeriod(payload.get("period", "monthly")),
            start_date=sd,
        ),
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


def _preview(args: dict[str, Any]) -> dict[str, Any]:
    """Strip large fields from args so the SSE preview stays small."""
    out: dict[str, Any] = {}
    for k, v in args.items():
        if isinstance(v, str) and len(v) > 80:
            out[k] = v[:77] + "..."
        else:
            out[k] = v
    return out


def _derive_title(user_text: str) -> str:
    """First-line truncated to 80 chars — used as the session title."""
    first = user_text.strip().splitlines()[0] if user_text.strip() else "New chat"
    return first[:80]


# ---------------------------------------------------------------------------
# Tool-loop helpers
# ---------------------------------------------------------------------------


def _tools_for(names: list[str]) -> list[dict[str, Any]]:
    return [*tool_definitions(names), tool_routing.SEARCH_TOOLS_DEFINITION]


def _tool_name(raw: str) -> str:
    """gpt-oss sometimes prefixes names: "functions.list_transactions",
    "tool:propose_create_transaction", "tool_list_transactions"."""
    return re.split(r"[.:]", raw)[-1].removeprefix("tool_")


def _parse_args(raw: str) -> dict[str, Any] | None:
    try:
        args = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return None
    return args if isinstance(args, dict) else None


def _step_label(name: str) -> str:
    if name.startswith("propose_"):
        return "Drafting the change"
    return _STEP_LABELS.get(name, f"Running {name.replace('_', ' ')}")


async def _run_tool(
    name: str,
    args: dict[str, Any] | None,
    tool_names: list[str],
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    if args is None:
        return {"ok": False, "error": "Arguments were not a JSON object. Call the tool again."}
    if name == tool_routing.SEARCH_TOOLS:
        query = str(args.get("query", ""))
        added = tool_routing.search_tools(query, tool_names)
        llm_usage.logger.info("agent search_tools %r -> %s", query, added)
        if not added:
            return {"ok": False, "error": "No other tools match. Try different words."}
        return {
            "ok": True,
            "added": [{"name": n, "summary": tool_registry.REGISTRY[n].summary} for n in added],
        }
    return await tool_registry.dispatch(
        name, args, session=session, user_id=user_id, session_id=session_id
    )


async def _month_snapshot(session: AsyncSession, user_id: uuid.UUID, today: date) -> str:
    """This month so far, for the system prompt: answers "how much did I
    spend" and "what's my top category" without a tool round."""
    try:
        summary = await analytics_service.monthly_summary(
            session, user_id, month=today.strftime("%Y-%m")
        )
        cats = await analytics_service.category_breakdown(
            session,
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
