import logging
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import local_time
from app.core.exceptions import NotFoundError
from app.models.account import Account
from app.models.transaction import Transaction
from app.schemas.common import PaginatedResponse
from app.schemas.transaction import (
    TransactionCreate,
    TransactionGroup,
    TransactionListResponse,
    TransactionResponse,
    TransactionUpdate,
)

logger = logging.getLogger(__name__)


def _to_response(txn: Transaction, tz: ZoneInfo) -> TransactionResponse:
    """Build a TransactionResponse from an ORM Transaction with eager-loaded
    `allocations` and `category`. Computes the `distribution` payload from
    allocations so the API surface always reflects the truth in DB. ``tz``
    is the user's: a month's slice is "projected" until that month starts
    for them."""
    # Avoid circular import at module load time.
    from app.services.distribution_service import build_distribution_summary

    response = TransactionResponse.model_validate(txn)
    response.distribution = build_distribution_summary(
        list(txn.allocations or []), local_time.today_in(tz)
    )
    return response


async def list_transactions(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    page: int = 1,
    per_page: int = 20,
    category_id: uuid.UUID | None = None,
    transaction_type: str | None = None,
    payment_method: str | None = None,
    status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    amount_min: float | None = None,
    amount_max: float | None = None,
    merchant: str | None = None,
    search: str | None = None,
    sort_by: str = "occurred_at",
    sort_order: str = "desc",
    group_by_date: bool = False,
) -> TransactionListResponse:
    tz = await local_time.tz_of(session, user_id)
    query = (
        select(Transaction)
        .where(Transaction.user_id == user_id)
        .options(selectinload(Transaction.category))
    )
    count_query = (
        select(func.count()).select_from(Transaction).where(Transaction.user_id == user_id)
    )

    query = _apply_filters(
        query,
        category_id,
        transaction_type,
        payment_method,
        status,
        tz,
        date_from,
        date_to,
        amount_min,
        amount_max,
        merchant,
        search,
    )
    count_query = _apply_filters(
        count_query,
        category_id,
        transaction_type,
        payment_method,
        status,
        tz,
        date_from,
        date_to,
        amount_min,
        amount_max,
        merchant,
        search,
    )

    total_result = await session.execute(count_query)
    total_items = total_result.scalar() or 0

    sort_col = getattr(Transaction, sort_by, Transaction.occurred_at)
    if sort_order == "asc":
        query = query.order_by(sort_col.asc())
    else:
        query = query.order_by(sort_col.desc())

    offset = (page - 1) * per_page
    query = query.offset(offset).limit(per_page)

    result = await session.execute(query)
    transactions = result.scalars().all()

    tx_responses = [_to_response(t, tz) for t in transactions]

    today = local_time.today_in(tz)
    groups = (
        _group_by_date(tx_responses, tz, today)
        if group_by_date
        else _single_group(tx_responses, today)
    )

    return TransactionListResponse(
        groups=groups,
        pagination=PaginatedResponse(
            page=page,
            per_page=per_page,
            total_items=total_items,
            total_pages=max(1, -(-total_items // per_page)),
        ),
    )


async def get_transaction(
    session: AsyncSession, user_id: uuid.UUID, transaction_id: uuid.UUID
) -> TransactionResponse:
    txn = await _get_transaction_or_404(session, user_id, transaction_id)
    return _to_response(txn, await local_time.tz_of(session, user_id))


async def _apply_to_balance(
    session: AsyncSession,
    account_id: uuid.UUID,
    transaction_type: str,
    amount: Decimal | float,
) -> None:
    """Atomically apply a transaction's impact to account.balance.

    Uses ``UPDATE accounts SET balance = balance ± :amount WHERE id = :id``
    so two concurrent writers can't race-clobber each other (the row is
    locked for the duration of the UPDATE). Caller is responsible for
    verifying ownership before calling — this helper trusts its inputs.

    No-ops silently if the account row is missing (e.g. hard-deleted).
    """
    delta = amount if transaction_type == "income" else -amount
    await session.execute(
        update(Account).where(Account.id == account_id).values(balance=Account.balance + delta)
    )


async def _reverse_balance(
    session: AsyncSession,
    account_id: uuid.UUID,
    transaction_type: str,
    amount: Decimal | float,
) -> None:
    """Inverse of :func:`_apply_to_balance`. Used by delete and by update
    when the original txn's impact needs to be unwound before applying the
    new values."""
    inverted = "income" if transaction_type == "expense" else "expense"
    await _apply_to_balance(session, account_id, inverted, amount)


async def create_transaction(
    session: AsyncSession,
    user_id: uuid.UUID,
    data: TransactionCreate,
    *,
    recurring_id: uuid.UUID | None = None,
) -> TransactionResponse:
    # Verify account belongs to user (don't hold the row — atomic UPDATE
    # in _apply_to_balance handles the actual mutation).
    owner_ok = await session.scalar(
        select(Account.id).where(
            Account.id == data.account_id,
            Account.user_id == user_id,
            Account.is_active.is_(True),
        )
    )
    if not owner_ok:
        raise NotFoundError("Account", str(data.account_id))

    txn_data = data.model_dump()
    occurred_at = txn_data.pop("occurred_at", None) or datetime.now(UTC)

    txn = Transaction(
        user_id=user_id,
        occurred_at=occurred_at,
        recurring_transaction_id=recurring_id,
        **txn_data,
    )
    session.add(txn)

    await _apply_to_balance(session, data.account_id, data.transaction_type, data.amount)

    await session.flush()
    await session.refresh(txn)
    await session.refresh(txn, ["category", "allocations"])
    return _to_response(txn, await local_time.tz_of(session, user_id))


async def update_transaction(
    session: AsyncSession,
    user_id: uuid.UUID,
    transaction_id: uuid.UUID,
    data: TransactionUpdate,
) -> TransactionResponse:
    txn = await _get_transaction_or_404(session, user_id, transaction_id)
    update_data = data.model_dump(exclude_unset=True)

    # Snapshot the impact BEFORE mutating fields. account_id is intentionally
    # not part of TransactionUpdate today (no UX to transfer txns across
    # accounts yet), so we don't branch on it — if that ever changes, snapshot
    # old_account_id too and handle the cross-account reverse/apply.
    old_amount = txn.amount
    old_type = txn.transaction_type

    for field, value in update_data.items():
        setattr(txn, field, value)

    # Only touch balances when one of the impact fields actually changed.
    # A pure description/category/notes edit is balance-neutral.
    if update_data.keys() & {"amount", "transaction_type"}:
        await _reverse_balance(session, txn.account_id, old_type, old_amount)
        await _apply_to_balance(session, txn.account_id, txn.transaction_type, txn.amount)

    await session.flush()
    await session.refresh(txn)
    await session.refresh(txn, ["category", "allocations"])
    return _to_response(txn, await local_time.tz_of(session, user_id))


async def delete_transaction(
    session: AsyncSession, user_id: uuid.UUID, transaction_id: uuid.UUID
) -> None:
    txn = await _get_transaction_or_404(session, user_id, transaction_id)
    await _reverse_balance(session, txn.account_id, txn.transaction_type, txn.amount)
    await session.delete(txn)
    await session.flush()


async def get_recent_transactions(
    session: AsyncSession, user_id: uuid.UUID, limit: int = 10
) -> list[TransactionResponse]:
    result = await session.execute(
        select(Transaction)
        .where(Transaction.user_id == user_id)
        .options(selectinload(Transaction.category))
        .order_by(Transaction.occurred_at.desc())
        .limit(limit)
    )
    transactions = result.scalars().all()
    tz = await local_time.tz_of(session, user_id)
    return [_to_response(t, tz) for t in transactions]


def _apply_filters(
    query: Select[Any],
    category_id: uuid.UUID | None,
    transaction_type: str | None,
    payment_method: str | None,
    status: str | None,
    tz: ZoneInfo,
    date_from: date | None,
    date_to: date | None,
    amount_min: float | None,
    amount_max: float | None,
    merchant: str | None,
    search: str | None,
) -> Select[Any]:
    if category_id:
        query = query.where(Transaction.category_id == category_id)
    if transaction_type:
        query = query.where(Transaction.transaction_type == transaction_type)
    if payment_method:
        query = query.where(Transaction.payment_method == payment_method)
    if status:
        query = query.where(Transaction.status == status)
    # The user's own days, as plain ranges the occurred_at index can serve.
    query = query.where(*local_time.within_days(Transaction.occurred_at, tz, date_from, date_to))
    if amount_min is not None:
        query = query.where(Transaction.amount >= amount_min)
    if amount_max is not None:
        query = query.where(Transaction.amount <= amount_max)
    if merchant:
        query = query.where(Transaction.merchant_name.ilike(f"%{merchant}%"))
    if search:
        query = query.where(
            Transaction.merchant_name.ilike(f"%{search}%")
            | Transaction.description.ilike(f"%{search}%")
            | Transaction.notes.ilike(f"%{search}%")
        )
    return query


def _group_by_date(
    transactions: list[TransactionResponse], tz: ZoneInfo, today: date
) -> list[TransactionGroup]:
    """One group per day on the user's own calendar."""
    groups: dict[date, list[TransactionResponse]] = {}
    for txn in transactions:
        d = txn.occurred_at.astimezone(tz).date()
        groups.setdefault(d, []).append(txn)

    result = []
    for d in sorted(groups.keys(), reverse=True):
        diff = (today - d).days
        if diff == 0:
            label = "Today"
        elif diff == 1:
            label = "Yesterday"
        else:
            label = d.strftime("%B %d, %Y")

        result.append(TransactionGroup(date=d, label=label, transactions=groups[d]))

    return result


def _single_group(transactions: list[TransactionResponse], today: date) -> list[TransactionGroup]:
    if not transactions:
        return []
    return [
        TransactionGroup(
            date=today,
            label="All",
            transactions=transactions,
        )
    ]


async def _get_transaction_or_404(
    session: AsyncSession, user_id: uuid.UUID, transaction_id: uuid.UUID
) -> Transaction:
    result = await session.execute(
        select(Transaction)
        .where(Transaction.id == transaction_id, Transaction.user_id == user_id)
        .options(selectinload(Transaction.category))
    )
    txn = result.scalar_one_or_none()
    if not txn:
        raise NotFoundError("Transaction", str(transaction_id))
    return txn
