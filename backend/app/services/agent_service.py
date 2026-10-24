"""Agent run-turn service.

Pipeline:
  1. resolve session (create if missing) + persist the user message.
  2. build planning + reply prompts with USER CONTEXT.
  3. planning loop (up to 5 rounds):
       - call Groq llama-3.3-70b with envelope JSON mode.
       - validate envelope (pydantic). on ValidationError, re-prompt with
         the error appended. up to 2 retries per round.
       - if envelope.tools: dispatch via tool_registry, asyncio.gather,
         append results to running tape, emit tool.start + tool.result
         SSE events.
       - if envelope.final: break.
  4. reply pass: call Groq llama-3.1-8b streamed; emit text.delta events.
  5. persist assistant message (content + tool_uses + tool_results),
     emit done.

P1 has no proposals (P3 adds them). Any envelope that includes one is
rejected as "proposals not enabled yet" so the planner self-corrects.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from pydantic import ValidationError
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import groq_client, tool_registry
from app.agent.envelope import Envelope, ToolCall
from app.agent.system_prompt import UserContext, planning_prompt, reply_prompt
from app.config import settings
from app.core.exceptions import NotFoundError
from app.models.chat import ChatMessage, ChatSession
from app.models.user import User

logger = logging.getLogger(__name__)

# From settings so a provider retiring a model is a config change, not a
# code change (Groq dropped the Llama 3.x models these used to pin).
PLANNING_MODEL = settings.groq_chat_model
REPLY_MODEL = settings.groq_reply_model

MAX_PLANNING_ROUNDS = 5
MAX_ENVELOPE_RETRIES = 2
MAX_HISTORY_TURNS = 12

# Stands in for the reply when its stream fails after a card was proposed.
PROPOSAL_FALLBACK_REPLY = "Here's the draft. Check it and save when it looks right."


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

    # Build prompts. UserContext is per-turn (today changes daily).
    ctx = UserContext(
        first_name=user.first_name,
        preferred_currency=user.preferred_currency,
        today=datetime.now(UTC).date(),
    )
    planning_sys = planning_prompt(ctx)
    reply_sys = reply_prompt(ctx)

    history = await _load_history(session, chat.id)

    # ---- Planning loop ----------------------------------------------------
    turn_so_far: list[dict[str, str]] = []
    tool_uses: list[dict[str, Any]] = []
    tool_results: list[dict[str, Any]] = []

    final_proposal: dict[str, Any] | None = None

    try:
        for _round_idx in range(MAX_PLANNING_ROUNDS):
            envelope = await _planning_round(planning_sys, history, turn_so_far)

            # P3+: proposals are allowed. The planner has already
            # called a propose_* tool (which persisted an
            # agent_proposals row in the prior round) — its envelope's
            # `proposal` block carries the proposal_id + payload to
            # surface as a confirmation card.
            if envelope.proposal is not None:
                if not _is_grounded_proposal(envelope.proposal, tool_results):
                    # Hallucination guard: the planner emitted a proposal
                    # whose proposal_id didn't come from any propose_*
                    # tool we ran this turn. Re-prompt so it self-corrects.
                    turn_so_far.append(
                        {
                            "role": "assistant",
                            "content": envelope.model_dump_json(),
                        }
                    )
                    turn_so_far.append(
                        {
                            "role": "user",
                            "content": (
                                "Your proposal.payload.proposal_id was not "
                                "produced by any tool this turn. Call a "
                                "propose_* tool first, then re-emit the "
                                "envelope with the proposal_id from its "
                                "result."
                            ),
                        }
                    )
                    continue

                final_proposal = envelope.proposal.model_dump()
                proposal_event = {
                    "proposal_id": final_proposal["payload"].get("proposal_id"),
                    "kind": final_proposal["kind"],
                    "payload": final_proposal["payload"],
                }
                # The card's Save is live the moment it renders, while the
                # reply may stream for a while yet (longer under Groq
                # backoff). Commit first so the proposal row is visible to
                # the commit request instead of 404ing.
                await session.commit()
                yield _sse("card.proposal", proposal_event)
                # The Workspace pane on web is a read-only mirror of the
                # active proposal. Emit the same shape under a separate
                # event so a future side-pane on a non-chat surface can
                # subscribe to just that channel.
                yield _sse("workspace.update", proposal_event)

            if not envelope.tools:
                # No more tools → break and stream the reply.
                break

            # Emit tool.start for each, dispatch in parallel, emit results.
            this_round_uses = []
            this_round_results = []
            tasks = []
            for tc in envelope.tools:
                tool_id = str(uuid.uuid4())
                use_record = {
                    "tool_use_id": tool_id,
                    "name": tc.name,
                    "args": tc.args,
                    "step_summary": envelope.step_summary,
                }
                this_round_uses.append(use_record)
                yield _sse(
                    "tool.start",
                    {
                        "tool_id": tool_id,
                        "name": tc.name,
                        "args_preview": _preview(tc.args),
                        "step_summary": envelope.step_summary,
                    },
                )
                tasks.append(
                    tool_registry.dispatch(
                        tc.name,
                        tc.args,
                        session=session,
                        user_id=user.id,
                        session_id=chat.id,
                    )
                )

            results = await asyncio.gather(*tasks, return_exceptions=False)
            for use, result in zip(this_round_uses, results, strict=True):
                rec = {
                    "tool_use_id": use["tool_use_id"],
                    "result": result,
                    "ok": bool(result.get("ok")),
                }
                this_round_results.append(rec)
                # Strip ok/summary from the data payload — they're top-level on
                # the SSE event, so the frontend doesn't need them under `data`
                # too. Errors carry the message in `summary` already.
                data = {k: v for k, v in result.items() if k not in {"ok", "summary"}}
                yield _sse(
                    "tool.result",
                    {
                        "tool_id": use["tool_use_id"],
                        "summary": result.get("summary") or result.get("error") or "Done",
                        "ok": rec["ok"],
                        "data": data,
                    },
                )

            tool_uses.extend(this_round_uses)
            tool_results.extend(this_round_results)

            # Feed the envelope + tool results back to the planner for the
            # next round. Compact JSON; the planner only needs the data.
            turn_so_far.append(
                {
                    "role": "assistant",
                    "content": envelope.model_dump_json(),
                }
            )
            turn_so_far.append(
                {
                    "role": "user",
                    "content": json.dumps(
                        {"tool_results": this_round_results},
                        default=str,
                    ),
                }
            )
        else:
            # Hit the 5-round cap. Fall through to reply with whatever we have.
            logger.warning("planning loop hit MAX_PLANNING_ROUNDS")

        # ---- Reply pass ------------------------------------------------
        reply_history = (
            history
            + turn_so_far
            + [
                {
                    "role": "user",
                    "content": (
                        f"Original question: {user_text.strip()}\n\nWrite the final reply now."
                    ),
                }
            ]
        )
        pieces: list[str] = []
        try:
            async for chunk in groq_client.stream_chat(
                reply_history, system=reply_sys, model=REPLY_MODEL
            ):
                pieces.append(chunk)
                yield _sse("text.delta", {"delta": chunk})
        except groq_client.GroqError:
            # The card is already on screen; failing the turn here would
            # roll back its proposal row and its Save would 404. The card
            # says it all, so a stock line stands in for the reply.
            if final_proposal is None or pieces:
                raise
            logger.warning("reply stream failed after a proposal; using stock reply")
            pieces.append(PROPOSAL_FALLBACK_REPLY)
            yield _sse("text.delta", {"delta": PROPOSAL_FALLBACK_REPLY})

        final_text = "".join(pieces).strip() or "(no response)"
    except groq_client.GroqQuotaError:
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
    except groq_client.GroqError:
        logger.exception("agent turn groq failure")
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


def _is_grounded_proposal(proposal: Any, tool_results: list[dict[str, Any]]) -> bool:
    """Hallucination guard: the proposal's proposal_id must have appeared
    as the result of a propose_* tool earlier in this turn.

    Without this, the planner could fabricate a proposal_id that points
    nowhere, and the user's Save click would 404 confusingly. With it,
    the only legal path is: call propose_* → take the proposal_id from
    its result → echo it in the envelope's proposal block.
    """
    p_id = (proposal.payload or {}).get("proposal_id") if hasattr(proposal, "payload") else None
    if not p_id and isinstance(proposal, dict):
        p_id = proposal.get("payload", {}).get("proposal_id")
    if not p_id:
        return False
    for r in tool_results:
        result = r.get("result", {})
        if result.get("proposal_id") == p_id:
            return True
    return False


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


async def _planning_round(
    planning_sys: str,
    history: list[dict[str, str]],
    turn_so_far: list[dict[str, str]],
) -> Envelope:
    """One planning call with envelope validation + re-prompt-on-error."""
    messages = history + turn_so_far
    last_error: str | None = None
    for attempt in range(MAX_ENVELOPE_RETRIES + 1):
        sys = planning_sys
        if last_error is not None:
            sys = (
                f"{planning_sys}\n\n"
                f"YOUR LAST RESPONSE WAS INVALID: {last_error}\n"
                "Re-emit a valid envelope per the spec above."
            )
        try:
            raw = await groq_client.complete_json(
                messages,
                system=sys,
                model=PLANNING_MODEL,
                # When the 70B's TPD is exhausted, fall back to the 8B for
                # planning. The 8B has its own Groq daily bucket and is
                # already trusted with the reply stream. Quality dip > total
                # failure for the user.
                fallback_model=REPLY_MODEL,
            )
        except groq_client.GroqToolCallError as exc:
            # The model called a tool natively instead of writing the
            # envelope. Same intent: run it as a one-tool round.
            # Seen in the wild: "list_transactions", "tool_list_transactions",
            # "functions.list_transactions", "tool:propose_create_transaction".
            name = re.split(r"[.:]", exc.name)[-1].removeprefix("tool_")
            if name in tool_registry.REGISTRY:
                return Envelope(
                    tools=[ToolCall(name=name, args=exc.arguments)],
                    step_summary=f"Checking {name.replace('_', ' ')}",
                    final=False,
                )
            last_error = (
                f"you called '{exc.name}' as a native tool call. Do not call tools "
                "directly; list them in the envelope's tools array."
            )
            logger.warning("planner made an unknown native tool call: %s", exc.name)
            continue
        try:
            return Envelope.model_validate_json(raw)
        except ValidationError as exc:
            last_error = str(exc)[:400]
            logger.warning("envelope validation failed (attempt %d): %s", attempt + 1, last_error)
    # All retries exhausted — force a graceful exit.
    return Envelope(
        thought="planner gave invalid output after retries",
        tools=[],
        proposal=None,
        step_summary="",
        final=True,
    )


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
