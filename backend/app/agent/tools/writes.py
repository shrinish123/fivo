"""Write proposal tools.

Each ``propose_*`` tool builds an :class:`AgentProposal` row in status
``'proposed'`` and returns the proposal's id + the payload so the planner
can include them in the final envelope. The user's confirmation card
POSTs to ``/agent/proposals/{id}/commit`` which executes the real
service mutation by ``kind``.

Why ``propose_*`` returns a proposal row instead of directly mutating:
- writes have blast radius — money-changing operations need an explicit
  user "Save" before they hit the DB;
- the card UI is a kitchen-sink form — letting the user edit any field
  before commit means the proposal payload IS the form's initial state;
- replay/audit: every write the agent suggested (whether the user
  accepted it or not) lives in ``agent_proposals``.

``kind`` is constrained by a CHECK on the table, so a second write against
the same resource (edit a transaction, undo a distribution) reuses the
kind and discriminates with ``payload["op"]`` instead of inventing a new
kind. ``commit_proposal`` dispatches on (kind, op).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.tools.resolvers import resolve_account, resolve_category
from app.models.agent_proposal import AgentProposal
from app.models.recurring import RecurringTransaction
from app.models.transaction import Transaction

# Proposals expire 24h after creation. See plans/agent-plan.md §6.
PROPOSAL_TTL = timedelta(hours=24)


async def _persist(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    kind: str,
    payload: dict[str, Any],
) -> AgentProposal:
    """Insert the proposal row every propose_* tool ends with."""
    proposal = AgentProposal(
        user_id=user_id,
        session_id=session_id,
        kind=kind,
        payload=payload,
        status="proposed",
        expires_at=datetime.now(UTC) + PROPOSAL_TTL,
    )
    session.add(proposal)
    await session.flush()
    await session.refresh(proposal)
    return proposal


# ---------------------------------------------------------------------------
# propose_create_recurring
# ---------------------------------------------------------------------------


class ProposeCreateRecurringArgs(BaseModel):
    merchant: str = Field(..., min_length=1, max_length=200)
    amount: float = Field(..., gt=0)
    transaction_type: str = Field(default="expense", description="'expense' or 'income'.")
    category: str | None = Field(
        default=None, description="Category name (case-insensitive); optional."
    )
    frequency: str = Field(..., description="'daily', 'weekly', 'monthly', or 'yearly'.")
    interval: int = Field(
        default=1,
        ge=1,
        le=365,
        description="Number of <frequency> units between fires. e.g. weekly+2 = biweekly.",
    )
    start_date: date | None = Field(
        default=None,
        description=(
            "First date the rule should fire. Defaults to today. "
            "When today or in the past, the recurring service materializes "
            "the first occurrence immediately."
        ),
    )
    description: str | None = Field(default=None, max_length=500)


async def propose_create_recurring(
    args: ProposeCreateRecurringArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    """Persist an agent_proposals row of kind='recurring' and return its id.

    Reads the user's accounts + categories to resolve hints into ids
    (account: primary; category: name match). The card UI receives the
    full payload as its initial form state.
    """
    account = await resolve_account(session, user_id)
    if account is None:
        return {
            "ok": False,
            "error": ("User has no active account; can't propose a recurring rule without one."),
        }

    category = await resolve_category(session, user_id, args.category)

    sd = args.start_date or datetime.now(UTC).date()

    payload: dict[str, Any] = {
        "op": "create",
        "merchant_name": args.merchant,
        "amount": str(_round_money(args.amount)),
        "transaction_type": args.transaction_type,
        "category_id": str(category.id) if category else None,
        "category_name": category.name if category else args.category,
        "account_id": str(account.id),
        "account_name": account.name,
        "frequency": args.frequency,
        "interval": args.interval,
        "start_date": sd.isoformat(),
        "description": args.description,
        "payment_method": "card",
    }

    proposal = await _persist(
        session,
        user_id=user_id,
        session_id=session_id,
        kind="recurring",
        payload=payload,
    )

    summary = (
        f"Drafted recurring rule: {args.merchant} · "
        f"{args.frequency} every {args.interval} · "
        f"{_round_money(args.amount):.2f}"
    )
    return {
        "summary": summary,
        "proposal_id": str(proposal.id),
        "kind": "recurring",
        "payload": payload,
    }


def _round_money(amount: float) -> Decimal:
    return Decimal(str(amount)).quantize(Decimal("0.01"))


# ---------------------------------------------------------------------------
# propose_distribute_transaction
# ---------------------------------------------------------------------------


class ProposeDistributeTransactionArgs(BaseModel):
    transaction_id: uuid.UUID
    months: int = Field(
        ...,
        ge=2,
        le=24,
        description=(
            "Number of months across which to spread the impact "
            "(2-24). Spreading over 1 month is a no-op."
        ),
    )
    start_month: date | None = Field(
        default=None,
        description=(
            "First month of the distribution window (any day; we "
            "normalize to day 1). Defaults to the transaction's own "
            "month."
        ),
    )


async def propose_distribute_transaction(
    args: ProposeDistributeTransactionArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    """Draft a distribution plan for a single big-ticket purchase.

    Validates ownership and computes the per-month breakdown server-side
    so the card UI just renders the plan. The actual allocations don't
    get written until commit.
    """
    stmt = select(Transaction).where(
        Transaction.id == args.transaction_id,
        Transaction.user_id == user_id,
    )
    txn = (await session.execute(stmt)).scalar_one_or_none()
    if txn is None:
        return {
            "ok": False,
            "error": f"Transaction {args.transaction_id} not found",
        }
    if txn.recurring_transaction_id is not None:
        return {
            "ok": False,
            "error": (
                "Transaction came from a recurring rule and is already distributed cycle by cycle."
            ),
        }

    total = Decimal(str(txn.amount))
    if total <= 0:
        return {
            "ok": False,
            "error": "Transaction amount must be positive to distribute.",
        }

    start_month_raw = args.start_month or txn.occurred_at.date()
    start_month = start_month_raw.replace(day=1)

    months = args.months
    per_month = (total / months).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    last_amount = total - per_month * (months - 1)

    schedule: list[dict[str, Any]] = []
    cursor = start_month
    for i in range(months):
        amt = last_amount if i == months - 1 else per_month
        schedule.append(
            {
                "period_start": cursor.isoformat(),
                "amount": str(amt),
            }
        )
        # Advance one month.
        year = cursor.year + (cursor.month // 12)
        month = cursor.month % 12 + 1
        cursor = cursor.replace(year=year, month=month)

    payload: dict[str, Any] = {
        "op": "set",
        "transaction_id": str(txn.id),
        "merchant_name": txn.merchant_name,
        "total": str(total),
        "months": months,
        "start_month": start_month.isoformat(),
        "per_month": str(per_month),
        "schedule": schedule,
    }

    proposal = await _persist(
        session,
        user_id=user_id,
        session_id=session_id,
        kind="distribute",
        payload=payload,
    )

    summary = (
        f"Drafted distribution: {txn.merchant_name} "
        f"({total:.2f}) over {months} months "
        f"starting {start_month.isoformat()}"
    )
    return {
        "summary": summary,
        "proposal_id": str(proposal.id),
        "kind": "distribute",
        "payload": payload,
    }


# ---------------------------------------------------------------------------
# propose_pause_recurring / propose_cancel_recurring (batch)
# ---------------------------------------------------------------------------


class ProposeBatchRecurringArgs(BaseModel):
    """Shared args model for the pause + cancel batch audit tools."""

    recurring_ids: list[uuid.UUID] = Field(
        ...,
        min_length=1,
        max_length=50,
        description=(
            "UUIDs of recurring rules to act on. Get these from "
            "list_recurring(include_usage=true) first."
        ),
    )


async def _build_audit_payload(
    session: AsyncSession,
    user_id: uuid.UUID,
    args: ProposeBatchRecurringArgs,
    action: str,
) -> dict[str, Any]:
    """Common payload builder for pause/cancel. Validates ownership of every
    id (drops any foreign ones), returns the kitchen-sink payload + summary."""
    stmt = select(RecurringTransaction).where(
        RecurringTransaction.id.in_(args.recurring_ids),
        RecurringTransaction.user_id == user_id,
    )
    rules = (await session.execute(stmt)).scalars().all()
    items = [
        {
            "id": str(r.id),
            "merchant": r.merchant_name,
            "amount": str(_round_money(float(r.amount))),
            "frequency": r.frequency,
            "interval": r.interval,
            "is_active": r.is_active,
        }
        for r in rules
    ]
    payload = {
        "op": action,
        "action": action,
        "items": items,
        "recurring_ids": [str(r.id) for r in rules],
    }
    summary = f"Drafted {action} for {len(items)} recurring rule{'s' if len(items) != 1 else ''}"
    return {"payload": payload, "summary": summary, "count": len(items)}


async def propose_pause_recurring(
    args: ProposeBatchRecurringArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    built = await _build_audit_payload(session, user_id, args, action="pause")
    if built["count"] == 0:
        return {"ok": False, "error": "No matching recurring rules found"}
    proposal = await _persist(
        session,
        user_id=user_id,
        session_id=session_id,
        kind="audit",
        payload=built["payload"],
    )
    return {
        "summary": built["summary"],
        "proposal_id": str(proposal.id),
        "kind": "audit",
        "payload": built["payload"],
    }


async def propose_cancel_recurring(
    args: ProposeBatchRecurringArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    built = await _build_audit_payload(session, user_id, args, action="cancel")
    if built["count"] == 0:
        return {"ok": False, "error": "No matching recurring rules found"}
    proposal = await _persist(
        session,
        user_id=user_id,
        session_id=session_id,
        kind="audit",
        payload=built["payload"],
    )
    return {
        "summary": built["summary"],
        "proposal_id": str(proposal.id),
        "kind": "audit",
        "payload": built["payload"],
    }


# ---------------------------------------------------------------------------
# propose_create_transaction
# ---------------------------------------------------------------------------


class ProposeCreateTransactionArgs(BaseModel):
    merchant: str = Field(..., min_length=1, max_length=200)
    amount: float = Field(..., gt=0)
    transaction_type: str = Field(
        default="expense",
        description="'expense' (money out) or 'income' (money in).",
    )
    category: str | None = Field(
        default=None,
        description="Category name (case-insensitive); optional.",
    )
    occurred_at: datetime | None = Field(
        default=None,
        description=(
            "When it happened (ISO 8601). Leave out for anything from today: "
            "it defaults to now. Pass a date only for an earlier day."
        ),
    )
    description: str | None = Field(default=None, max_length=500)
    payment_method: str = Field(
        default="card",
        description="card | upi | bank_transfer | cash | wallet.",
    )


async def propose_create_transaction(
    args: ProposeCreateTransactionArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    """Draft an ad-hoc transaction (one-off expense or income).

    Closes the gap exposed by "add a transaction for X and distribute" —
    the agent was previously unable to *create* a transaction, only
    distribute an existing one. With this tool it can chain: propose
    create → user saves → user asks to distribute → propose distribute.
    """
    account = await resolve_account(session, user_id)
    if account is None:
        return {
            "ok": False,
            "error": ("User has no active account; can't create a transaction without one."),
        }
    category = await resolve_category(session, user_id, args.category)
    occurred = args.occurred_at or datetime.now(UTC)

    payload: dict[str, Any] = {
        "op": "create",
        "merchant_name": args.merchant,
        "amount": str(_round_money(args.amount)),
        "transaction_type": args.transaction_type,
        "category_id": str(category.id) if category else None,
        "category_name": category.name if category else args.category,
        "account_id": str(account.id),
        "account_name": account.name,
        "occurred_at": occurred.isoformat(),
        "description": args.description,
        "payment_method": args.payment_method,
    }

    proposal = await _persist(
        session,
        user_id=user_id,
        session_id=session_id,
        kind="transaction",
        payload=payload,
    )

    summary = (
        f"Drafted transaction: {args.merchant} · "
        f"{args.transaction_type} · {_round_money(args.amount):.2f}"
    )
    return {
        "summary": summary,
        "proposal_id": str(proposal.id),
        "kind": "transaction",
        "payload": payload,
    }


# ---------------------------------------------------------------------------
# propose_update_transaction / propose_delete_transaction
# ---------------------------------------------------------------------------


class ProposeUpdateTransactionArgs(BaseModel):
    transaction_id: uuid.UUID
    merchant: str | None = Field(default=None, min_length=1, max_length=200)
    amount: float | None = Field(default=None, gt=0)
    transaction_type: str | None = Field(default=None, description="'expense' or 'income'.")
    category: str | None = Field(default=None, description="Category name (case-insensitive).")
    payment_method: str | None = Field(
        default=None, description="card | upi | bank_transfer | cash | wallet."
    )
    description: str | None = Field(default=None, max_length=500)


async def propose_update_transaction(
    args: ProposeUpdateTransactionArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    """Draft an edit to an existing transaction.

    Only the fields the planner names change; everything else is seeded
    from the current row so the confirmation card renders a complete form
    and the user can see what they're editing. ``previous`` carries the
    pre-edit snapshot for the card's before/after strip.
    """
    txn = await _owned_transaction(session, user_id, args.transaction_id)
    if txn is None:
        return {
            "ok": False,
            "error": f"Transaction {args.transaction_id} not found",
        }

    category_id = txn.category_id
    category_name: str | None = None
    if args.category is not None:
        category = await resolve_category(session, user_id, args.category)
        if category is None:
            return {
                "ok": False,
                "error": (
                    f"No category matches '{args.category}'. Call "
                    "list_categories to see the valid names, then retry."
                ),
            }
        category_id = category.id
        category_name = category.name

    amount = _round_money(args.amount) if args.amount is not None else Decimal(str(txn.amount))

    changed = [
        field
        for field, value in (
            ("merchant", args.merchant),
            ("amount", args.amount),
            ("transaction_type", args.transaction_type),
            ("category", args.category),
            ("payment_method", args.payment_method),
            ("description", args.description),
        )
        if value is not None
    ]
    if not changed:
        return {
            "ok": False,
            "error": (
                "No fields to update — pass at least one of merchant, "
                "amount, transaction_type, category, payment_method or "
                "description."
            ),
        }

    payload: dict[str, Any] = {
        "op": "update",
        "transaction_id": str(txn.id),
        "merchant_name": args.merchant or txn.merchant_name,
        "amount": str(amount),
        "transaction_type": args.transaction_type or txn.transaction_type,
        "category_id": str(category_id) if category_id else None,
        "category_name": category_name,
        "payment_method": args.payment_method or txn.payment_method,
        "description": (args.description if args.description is not None else txn.description),
        "changed_fields": changed,
        "previous": {
            "merchant_name": txn.merchant_name,
            "amount": str(Decimal(str(txn.amount))),
            "transaction_type": txn.transaction_type,
            "payment_method": txn.payment_method,
            "description": txn.description,
        },
    }

    proposal = await _persist(
        session,
        user_id=user_id,
        session_id=session_id,
        kind="transaction",
        payload=payload,
    )
    summary = f"Drafted edit to {txn.merchant_name}: {', '.join(changed)} to change"
    return {
        "summary": summary,
        "proposal_id": str(proposal.id),
        "kind": "transaction",
        "payload": payload,
    }


class ProposeDeleteTransactionArgs(BaseModel):
    transaction_id: uuid.UUID


async def propose_delete_transaction(
    args: ProposeDeleteTransactionArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    """Draft a deletion. The card is read-only — a delete has no fields
    worth editing, only the details the user needs to recognise the row
    before they destroy it."""
    txn = await _owned_transaction(session, user_id, args.transaction_id)
    if txn is None:
        return {
            "ok": False,
            "error": f"Transaction {args.transaction_id} not found",
        }

    payload: dict[str, Any] = {
        "op": "delete",
        "transaction_id": str(txn.id),
        "merchant_name": txn.merchant_name,
        "amount": str(Decimal(str(txn.amount))),
        "transaction_type": txn.transaction_type,
        "occurred_at": txn.occurred_at.isoformat(),
    }
    proposal = await _persist(
        session,
        user_id=user_id,
        session_id=session_id,
        kind="transaction",
        payload=payload,
    )
    return {
        "summary": (f"Drafted deletion: {txn.merchant_name} · {Decimal(str(txn.amount)):.2f}"),
        "proposal_id": str(proposal.id),
        "kind": "transaction",
        "payload": payload,
    }


async def _owned_transaction(
    session: AsyncSession, user_id: uuid.UUID, transaction_id: uuid.UUID
) -> Transaction | None:
    stmt = select(Transaction).where(
        Transaction.id == transaction_id,
        Transaction.user_id == user_id,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


# ---------------------------------------------------------------------------
# propose_update_recurring
# ---------------------------------------------------------------------------


class ProposeUpdateRecurringArgs(BaseModel):
    recurring_id: uuid.UUID
    amount: float | None = Field(default=None, gt=0)
    frequency: str | None = Field(
        default=None, description="'daily', 'weekly', 'monthly', or 'yearly'."
    )
    interval: int | None = Field(default=None, ge=1, le=365)
    category: str | None = Field(default=None, description="Category name (case-insensitive).")
    description: str | None = Field(default=None, max_length=500)


async def propose_update_recurring(
    args: ProposeUpdateRecurringArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    """Draft an amendment to an existing recurring rule — a rent hike, a
    subscription price change, a switch from monthly to yearly billing.

    Distinct from pause/cancel: the rule keeps running, with new terms.
    """
    stmt = select(RecurringTransaction).where(
        RecurringTransaction.id == args.recurring_id,
        RecurringTransaction.user_id == user_id,
    )
    rule = (await session.execute(stmt)).scalar_one_or_none()
    if rule is None:
        return {
            "ok": False,
            "error": f"Recurring rule {args.recurring_id} not found",
        }

    category_id = rule.category_id
    category_name: str | None = None
    if args.category is not None:
        category = await resolve_category(session, user_id, args.category)
        if category is None:
            return {
                "ok": False,
                "error": (
                    f"No category matches '{args.category}'. Call "
                    "list_categories to see the valid names, then retry."
                ),
            }
        category_id = category.id
        category_name = category.name

    changed = [
        field
        for field, value in (
            ("amount", args.amount),
            ("frequency", args.frequency),
            ("interval", args.interval),
            ("category", args.category),
            ("description", args.description),
        )
        if value is not None
    ]
    if not changed:
        return {
            "ok": False,
            "error": (
                "No fields to update — pass at least one of amount, "
                "frequency, interval, category or description. To stop "
                "the rule entirely use propose_pause_recurring or "
                "propose_cancel_recurring."
            ),
        }

    amount = _round_money(args.amount) if args.amount is not None else Decimal(str(rule.amount))
    payload: dict[str, Any] = {
        "op": "update",
        "recurring_id": str(rule.id),
        "merchant_name": rule.merchant_name,
        "amount": str(amount),
        "frequency": args.frequency or rule.frequency,
        "interval": args.interval or rule.interval,
        "category_id": str(category_id) if category_id else None,
        "category_name": category_name,
        "description": (args.description if args.description is not None else rule.description),
        "changed_fields": changed,
        "previous": {
            "amount": str(Decimal(str(rule.amount))),
            "frequency": rule.frequency,
            "interval": rule.interval,
            "description": rule.description,
        },
    }
    proposal = await _persist(
        session,
        user_id=user_id,
        session_id=session_id,
        kind="recurring",
        payload=payload,
    )
    return {
        "summary": (f"Drafted change to {rule.merchant_name}: {', '.join(changed)} to change"),
        "proposal_id": str(proposal.id),
        "kind": "recurring",
        "payload": payload,
    }


# ---------------------------------------------------------------------------
# propose_clear_distribution
# ---------------------------------------------------------------------------


class ProposeClearDistributionArgs(BaseModel):
    transaction_id: uuid.UUID


async def propose_clear_distribution(
    args: ProposeClearDistributionArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    """Draft an undo of a distribution — the full amount snaps back to the
    transaction's own month.

    This is the inverse of propose_distribute_transaction and the only way
    the user can walk back a spread they regret.
    """
    txn = await _owned_transaction(session, user_id, args.transaction_id)
    if txn is None:
        return {
            "ok": False,
            "error": f"Transaction {args.transaction_id} not found",
        }

    from app.models.transaction_allocation import TransactionAllocation

    alloc_stmt = select(TransactionAllocation).where(
        TransactionAllocation.transaction_id == txn.id
    )
    allocations = (await session.execute(alloc_stmt)).scalars().all()
    if not allocations:
        return {
            "ok": False,
            "error": (
                f"Transaction {args.transaction_id} is not distributed; there is nothing to clear."
            ),
        }

    payload: dict[str, Any] = {
        "op": "clear",
        "transaction_id": str(txn.id),
        "merchant_name": txn.merchant_name,
        "total": str(Decimal(str(txn.amount))),
        "months": len(allocations),
        "restore_month": txn.occurred_at.date().replace(day=1).isoformat(),
    }
    proposal = await _persist(
        session,
        user_id=user_id,
        session_id=session_id,
        kind="distribute",
        payload=payload,
    )
    return {
        "summary": (
            f"Drafted undo: {txn.merchant_name} back to a single month "
            f"(was spread over {len(allocations)})"
        ),
        "proposal_id": str(proposal.id),
        "kind": "distribute",
        "payload": payload,
    }


# ---------------------------------------------------------------------------
# propose_create_budget
# ---------------------------------------------------------------------------


class ProposeCreateBudgetArgs(BaseModel):
    category: str = Field(
        ...,
        min_length=1,
        description=(
            "Category to budget for. Part of the name is enough ('food' "
            "matches 'Food & Dining'), so don't look categories up first. "
            "Required — the cross-category overall budget is set during "
            "onboarding, not by the agent."
        ),
    )
    amount: float = Field(..., gt=0)
    period: str = Field(
        default="monthly",
        description="'monthly' (default), 'quarterly', or 'yearly'.",
    )
    start_date: date | None = Field(
        default=None,
        description=("First day the budget applies. Defaults to the first of the current month."),
    )


_BUDGET_PERIODS = {"monthly", "quarterly", "yearly"}


async def propose_create_budget(
    args: ProposeCreateBudgetArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    """Draft a category budget.

    Guards against a duplicate: if an active budget already exists for the
    category, the right move is to edit the existing one, so we return an
    error the planner can act on rather than stacking a second bar.
    """
    period = args.period.strip().lower()
    if period not in _BUDGET_PERIODS:
        return {
            "ok": False,
            "error": (
                f"Unsupported budget period '{args.period}'; use monthly, quarterly or yearly."
            ),
        }

    category = await resolve_category(session, user_id, args.category)
    if category is None:
        return {
            "ok": False,
            "error": (
                f"No category matches '{args.category}'. Call "
                "list_categories to see the valid names, then retry."
            ),
        }

    from app.models.budget import Budget

    existing_stmt = select(Budget).where(
        Budget.user_id == user_id,
        Budget.category_id == category.id,
        Budget.is_active.is_(True),
    )
    existing = (await session.execute(existing_stmt)).scalars().first()
    if existing is not None:
        return {
            "ok": False,
            "error": (
                f"An active budget for '{category.name}' already exists "
                f"({Decimal(str(existing.amount)):.2f} per "
                f"{existing.period}). Tell the user rather than creating a "
                "second one."
            ),
        }

    sd = args.start_date or datetime.now(UTC).date().replace(day=1)

    payload: dict[str, Any] = {
        "op": "create",
        "category_id": str(category.id),
        "category_name": category.name,
        "amount": str(_round_money(args.amount)),
        "period": period,
        "start_date": sd.isoformat(),
    }
    proposal = await _persist(
        session,
        user_id=user_id,
        session_id=session_id,
        kind="budget",
        payload=payload,
    )
    # "monthly" → "month", "quarterly" → "quarter", "yearly" → "year".
    unit = period[:-2]
    return {
        "summary": (
            f"Drafted budget: {category.name} · {_round_money(args.amount):.2f} per {unit}"
        ),
        "proposal_id": str(proposal.id),
        "kind": "budget",
        "payload": payload,
    }
