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

from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.tools import when
from app.agent.tools.resolvers import resolve_account, resolve_category
from app.core import local_time
from app.models.agent_proposal import AgentProposal
from app.models.recurring import RecurringTransaction
from app.models.transaction import Transaction
from app.services import category_service, merchant_category_service

# Proposals expire 24h after creation. See plans/agent-plan.md §6.
PROPOSAL_TTL = timedelta(hours=24)

_last_drafted = datetime.min.replace(tzinfo=UTC)


def _drafted_now() -> datetime:
    """A creation time later than the one before it. The database default
    is the transaction's start, so drafts made in one transaction would
    share a time, and a call numbers its drafts in the order they were
    made ("number 2 was 150")."""
    global _last_drafted
    _last_drafted = max(datetime.now(UTC), _last_drafted + timedelta(microseconds=1))
    return _last_drafted


async def _persist(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    kind: str,
    payload: dict[str, Any],
) -> AgentProposal:
    """Insert the proposal row every propose_* tool ends with."""
    now = _drafted_now()
    proposal = AgentProposal(
        user_id=user_id,
        session_id=session_id,
        kind=kind,
        payload=payload,
        status="proposed",
        created_at=now,
        expires_at=now + PROPOSAL_TTL,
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
    start_date: when.ComingDay = Field(
        default=None,
        description=(
            "First date the rule should fire. Defaults to today. "
            "When today or in the past, the recurring service materializes "
            f"the first occurrence immediately. {when.COMING_DAY}"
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

    sd = args.start_date or await local_time.today_of(session, user_id)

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


def _even_split(
    total: Decimal, months: int, start_month: date
) -> tuple[Decimal, list[dict[str, Any]]]:
    """``total`` over ``months`` months from ``start_month`` (its first
    day): the per-month amount, and the schedule a card shows. The rounding
    remainder lands in the last month, as distribution_service does it."""
    per_month = (total / months).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    last_amount = total - per_month * (months - 1)
    schedule: list[dict[str, Any]] = []
    cursor = start_month.replace(day=1)
    for i in range(months):
        amt = last_amount if i == months - 1 else per_month
        schedule.append({"period_start": cursor.isoformat(), "amount": str(amt)})
        # Advance one month.
        year = cursor.year + (cursor.month // 12)
        month = cursor.month % 12 + 1
        cursor = cursor.replace(year=year, month=month)
    return per_month, schedule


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
    start_month: when.SpreadMonth = Field(
        default=None,
        description=(
            "First month of the spread. Leave out to start in the "
            f"transaction's own month. {when.MONTH}"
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

    # The month it happened in for the user, which is where it counts now.
    tz = await local_time.tz_of(session, user_id)
    # A month named without a year is the one nearest the purchase.
    own_day = txn.occurred_at.astimezone(tz).date()
    start_month = (
        when.month_near(args.start_month, own_day, tz) if args.start_month else own_day
    ).replace(day=1)

    months = args.months
    per_month, schedule = _even_split(total, months, start_month)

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
# set_merchant_category
# ---------------------------------------------------------------------------


class SetMerchantCategoryArgs(BaseModel):
    merchant: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="The merchant or payee as the user names it, e.g. 'Swiggy'.",
    )
    category: str | None = Field(
        default=None,
        description=(
            "The category its transactions go under from now on. Leave out "
            "to drop the rule for this merchant."
        ),
    )

    @field_validator("merchant")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("merchant is empty")
        return v


async def set_merchant_category(
    args: SetMerchantCategoryArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    """ "From now on put Swiggy under Food". Saved at once: it is a filing
    preference, changes no transaction, and is undone by saying otherwise."""
    merchant = " ".join(args.merchant.split())
    if args.category is None:
        dropped = await merchant_category_service.stop_filing(session, user_id, merchant)
        if not dropped:
            return {"ok": False, "error": f"There is no rule for {merchant} to drop."}
        return {
            "summary": f"{merchant} is no longer filed under a fixed category",
            "saved": [{"merchant": merchant, "category": None}],
        }

    category = await resolve_category(session, user_id, args.category)
    if category is None:
        names = ", ".join(c.name for c in await category_service.list_categories(session, user_id))
        return {
            "ok": False,
            "error": (
                f"No category matches '{args.category}'. The user's categories: {names}. "
                "Ask which one they mean."
            ),
        }
    await merchant_category_service.always_file(session, user_id, merchant, category)
    elsewhere = await merchant_category_service.filed_elsewhere(
        session, user_id, merchant, category
    )
    result: dict[str, Any] = {
        "summary": f"{merchant} goes under {category.name} from now on",
        "saved": [{"merchant": merchant, "category": category.name}],
        "earlier_transactions_in_other_categories": elsewhere,
    }
    if elsewhere:
        result["note"] = (
            f"The {elsewhere} earlier {merchant} transaction"
            f"{'s' if elsewhere != 1 else ''} filed elsewhere are unchanged. "
            "Say so; offer to move them only if the user asks."
        )
    return result


# ---------------------------------------------------------------------------
# propose_create_transaction
# ---------------------------------------------------------------------------


class TransactionItem(BaseModel):
    merchant: str = Field(..., min_length=1, max_length=200)
    amount: float = Field(..., gt=0)
    transaction_type: str = Field(
        default="expense",
        description="'expense' (money out) or 'income' (money in).",
    )
    category: str | None = Field(
        default=None,
        description=(
            "The closest of the user's categories, by name (e.g. Food for a "
            "restaurant). Leave out when none fits or you don't know their "
            "categories: it is then filed the way that merchant was filed before."
        ),
    )
    occurred_at: when.Moment = Field(default=None, description=when.MOMENT)
    description: str | None = Field(default=None, max_length=500)
    payment_method: str | None = Field(
        default=None,
        description="card | upi | bank_transfer | cash | wallet. Leave out if they didn't say.",
    )
    spread_months: int | None = Field(
        default=None,
        ge=2,
        le=24,
        description=(
            "Only when the user wants this purchase counted over several "
            "months instead of all in the month it was paid ('spread it over "
            "6 months', 'count it from June to December'): how many months "
            "(2-24). The one draft then adds the expense and spreads it. "
            "Leave out otherwise."
        ),
    )
    spread_from: when.NearMonth = Field(
        default=None,
        description=(
            "With spread_months: the first month of the spread. Leave out "
            f"to start in the month it happened. {when.MONTH}"
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _dates_from_words(cls, data: Any, info: ValidationInfo) -> Any:
        """A spread named without a year starts in the month nearest the
        purchase, so the purchase's own date is settled first."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        bought = when.moment_in(data, "occurred_at", info)
        when.month_in(data, "spread_from", info, near=bought)
        return data

    @model_validator(mode="after")
    def _a_spread_is_for_an_expense(self) -> TransactionItem:
        if self.spread_from is not None and self.spread_months is None:
            raise ValueError("spread_from needs spread_months (how many months to spread over).")
        if self.spread_months is not None and self.transaction_type != "expense":
            raise ValueError("Only an expense can be spread over months.")
        return self


MAX_ITEMS = 10
# What an item is paid by when nobody said: a card in the app's chat,
# UPI on a phone call (who a call reaches pays by UPI or cash).
DEFAULT_PAID_BY = "card"
DEFAULT_PAID_BY_ON_CALL = "upi"


class ProposeCreateTransactionArgs(BaseModel):
    items: list[TransactionItem] = Field(
        ...,
        min_length=1,
        max_length=MAX_ITEMS,
        description=(
            "One entry per transaction, in the order the user gave them. Put "
            "every transaction from the user's message in this one call."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _one_item_without_the_list(cls, data: Any) -> Any:
        """Models drop the list for a single item: ``{"merchant": ...}`` or
        ``{"items": {...}}`` both mean one transaction."""
        if isinstance(data, dict):
            if "items" not in data and "merchant" in data:
                return {"items": [data]}
            if isinstance(data.get("items"), dict):
                return {**data, "items": [data["items"]]}
        return data


def paid_by_upi_unless_said(args: ProposeCreateTransactionArgs) -> ProposeCreateTransactionArgs:
    """The arguments as a phone call means them."""
    return args.model_copy(
        update={
            "items": [
                item.model_copy(
                    update={"payment_method": item.payment_method or DEFAULT_PAID_BY_ON_CALL}
                )
                for item in args.items
            ]
        }
    )


async def propose_create_transaction(
    args: ProposeCreateTransactionArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    """Draft one-off transactions (expenses or income), one draft each, so
    each can be saved, edited or dropped on its own."""
    account = await resolve_account(session, user_id)
    if account is None:
        return {
            "ok": False,
            "error": ("User has no active account; can't create a transaction without one."),
        }

    # The month a spread starts in is the user's own, as for a saved one.
    tz = await local_time.tz_of(session, user_id)
    proposals: list[dict[str, Any]] = []
    lines: list[str] = []
    for item in args.items:
        category = await resolve_category(session, user_id, item.category)
        if category is None and not (item.category or "").strip():
            # Nothing was named: file it as this merchant is always, or
            # was last, filed. A name that matches no category stays on
            # the card as typed, for the user to sort out.
            category = await merchant_category_service.category_for(
                session, user_id, item.merchant, item.transaction_type
            )
        occurred = item.occurred_at or datetime.now(UTC)
        payload: dict[str, Any] = {
            "op": "create",
            "merchant_name": item.merchant,
            "amount": str(_round_money(item.amount)),
            "transaction_type": item.transaction_type,
            "category_id": str(category.id) if category else None,
            "category_name": category.name if category else item.category,
            "account_id": str(account.id),
            "account_name": account.name,
            "occurred_at": occurred.isoformat(),
            "description": item.description,
            "payment_method": item.payment_method or DEFAULT_PAID_BY,
        }
        line = f"{item.merchant} · {item.transaction_type} · {_round_money(item.amount):.2f}"
        if item.spread_months:
            # Saved with the transaction, in the one draft: a spread needs
            # a transaction to hang on, and this one doesn't exist yet.
            start = (item.spread_from or occurred.astimezone(tz).date()).replace(day=1)
            per_month, schedule = _even_split(
                Decimal(str(_round_money(item.amount))), item.spread_months, start
            )
            payload["distribution"] = {
                "months": item.spread_months,
                # No month was named: the spread starts in the month the
                # purchase is dated, wherever the card's date ends up.
                "follows_date": item.spread_from is None,
                "start_month": start.isoformat(),
                "per_month": str(per_month),
                "schedule": schedule,
            }
            line += f" · spread over {item.spread_months} months from {start:%Y-%m}"
        proposal = await _persist(
            session,
            user_id=user_id,
            session_id=session_id,
            kind="transaction",
            payload=payload,
        )
        proposals.append(
            {"proposal_id": str(proposal.id), "kind": "transaction", "payload": payload}
        )
        lines.append(line)

    if len(lines) == 1:
        summary = f"Drafted transaction: {lines[0]}"
    else:
        summary = f"Drafted {len(lines)} transactions: " + "; ".join(lines)
    return {"summary": summary, "proposals": proposals}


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
        "restore_month": (
            txn.occurred_at.astimezone(await local_time.tz_of(session, user_id))
            .date()
            .replace(day=1)
            .isoformat()
        ),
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
# propose_set_budget
# ---------------------------------------------------------------------------

# What people say for the budget across every category.
OVERALL_NAMES = frozenset({"all", "overall", "total", "everything", "all spending", "none"})
OVERALL_LABEL = "Overall"


class ProposeSetBudgetArgs(BaseModel):
    category: str | None = Field(
        default=None,
        description=(
            "Category the budget is for. Part of the name is enough ('food' "
            "matches 'Food & Dining'), so don't look categories up first. "
            "Leave out, or pass 'all', for the overall budget across every "
            "category."
        ),
    )
    amount: float = Field(..., gt=0)
    period: str = Field(
        default="monthly",
        description="'monthly' (default), 'quarterly', or 'yearly'.",
    )
    start_date: when.MonthStartDay = Field(
        default=None,
        description=(
            "First day a new budget applies. Defaults to the first of this month. "
            f"{when.COMING_DAY}"
        ),
    )


_BUDGET_PERIODS = {"monthly", "quarterly", "yearly"}


async def propose_set_budget(
    args: ProposeSetBudgetArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    """Draft a budget: a new one, or a new amount for the one that exists.

    One budget per category: a category that already has an active budget
    for another period gets an error naming it, not a second bar.
    """

    period = args.period.strip().lower()
    if period not in _BUDGET_PERIODS:
        return {
            "ok": False,
            "error": (
                f"Unsupported budget period '{args.period}'; use monthly, quarterly or yearly."
            ),
        }

    hint = (args.category or "").strip()
    category = None
    if hint and hint.lower() not in OVERALL_NAMES:
        category = await resolve_category(session, user_id, hint)
        if category is None:
            return {
                "ok": False,
                "error": (
                    f"No category matches '{args.category}'. Ask which category "
                    "they mean (list_categories has the names)."
                ),
            }
    name = category.name if category else OVERALL_LABEL

    from app.services import budget_service

    rows = await budget_service.category_budgets(
        session, user_id, category.id if category else None
    )
    other = next((b for b in rows if b.is_active and b.period != period), None)
    if other is not None:
        return {
            "ok": False,
            "error": (
                f"'{name}' already has a {other.period} budget of "
                f"{Decimal(str(other.amount)):.2f}. Tell the user, and change that one "
                f"(period='{other.period}') if they want a new amount."
            ),
        }
    # A deleted budget keeps its row; setting it again is a new budget.
    existing = budget_service.current_budget(rows, period)
    active = existing if existing is not None and existing.is_active else None
    previous = _round_money(float(active.amount)) if active is not None else None

    sd = args.start_date or (await local_time.today_of(session, user_id)).replace(day=1)
    amount = _round_money(args.amount)
    payload: dict[str, Any] = {
        "op": "update" if previous is not None else "create",
        "category_id": str(category.id) if category else None,
        "category_name": name,
        "amount": str(amount),
        "period": period,
        # A change keeps the start of the budget it changes.
        "start_date": (active.start_date if active is not None else sd).isoformat(),
        "previous_amount": str(previous) if previous is not None else None,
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
    if previous is None:
        summary = f"Drafted budget: {name} · {amount:.2f} per {unit}"
    else:
        summary = f"Drafted budget change: {name} · {previous:.2f} to {amount:.2f} per {unit}"
    result: dict[str, Any] = {
        "summary": summary,
        "proposal_id": str(proposal.id),
        "kind": "budget",
        "payload": payload,
    }
    if active is not None and args.start_date is not None and args.start_date != active.start_date:
        # The result also says what the start date passed meant; without
        # this the reply would promise a start that isn't applied.
        result["warning"] = (
            f"This budget already exists and keeps its start ({active.start_date:%-d %b %Y}). "
            "The start date passed was not used: the new amount applies from now."
        )
    return result
