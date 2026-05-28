import logging
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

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


def _to_response(txn: Transaction) -> TransactionResponse:
    """Build a TransactionResponse from an ORM Transaction with eager-loaded
    `allocations` and `category`. Computes the `distribution` payload from
    allocations so the API surface always reflects the truth in DB."""
    # Avoid circular import at module load time.
    from app.services.distribution_service import build_distribution_summary

    response = TransactionResponse.model_validate(txn)
    response.distribution = build_distribution_summary(list(txn.allocations or []))
    return response


async def _embed_transaction(
    session: AsyncSession, transaction_id: uuid.UUID
) -> None:
    """Index/refresh the embedding row for a transaction.

    Runs inline in the request's session so a freshly-created transaction is
    immediately searchable. Soft-fails: a stub-backend or embedding-import
    error must never break a transaction write — manual `/rag/reindex` is the
    fallback. For bulk reindex (thousands of rows), the Celery worker path
    via `/rag/reindex` is still preferred."""
    try:
        from app.rag import indexer

        await indexer.index_transaction(session, transaction_id)
    except Exception:  # noqa: BLE001
        logger.warning(
            "inline embedding failed for transaction %s", transaction_id, exc_info=True
        )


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
    query = (
        select(Transaction)
        .where(Transaction.user_id == user_id)
        .options(selectinload(Transaction.category))
    )
    count_query = (
        select(func.count())
        .select_from(Transaction)
        .where(Transaction.user_id == user_id)
    )

    query = _apply_filters(
        query, category_id, transaction_type, payment_method,
        status, date_from, date_to, amount_min, amount_max, merchant, search,
    )
    count_query = _apply_filters(
        count_query, category_id, transaction_type, payment_method,
        status, date_from, date_to, amount_min, amount_max, merchant, search,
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

    tx_responses = [_to_response(t) for t in transactions]

    groups = _group_by_date(tx_responses) if group_by_date else _single_group(tx_responses)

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
    return _to_response(txn)


async def create_transaction(
    session: AsyncSession,
    user_id: uuid.UUID,
    data: TransactionCreate,
    *,
    recurring_id: uuid.UUID | None = None,
) -> TransactionResponse:
    # Verify account belongs to user
    account_result = await session.execute(
        select(Account).where(
            Account.id == data.account_id,
            Account.user_id == user_id,
            Account.is_active.is_(True),
        )
    )
    account = account_result.scalar_one_or_none()
    if not account:
        raise NotFoundError("Account", str(data.account_id))

    txn_data = data.model_dump()
    occurred_at = txn_data.pop("occurred_at", None) or datetime.now(UTC)

    txn = Transaction(
        user_id=user_id,
        occurred_at=occurred_at,
        recurring_transaction_id=recurring_id,
        **txn_data,
    )

    # Update account balance
    if data.transaction_type == "expense":
        account.balance -= data.amount
    else:
        account.balance += data.amount

    txn.balance_after = account.balance

    session.add(txn)
    await session.flush()

    # Re-load with category relationship
    await session.refresh(txn)
    await session.refresh(txn, ["category", "allocations"])
    await _embed_transaction(session, txn.id)
    return _to_response(txn)


async def update_transaction(
    session: AsyncSession,
    user_id: uuid.UUID,
    transaction_id: uuid.UUID,
    data: TransactionUpdate,
) -> TransactionResponse:
    txn = await _get_transaction_or_404(session, user_id, transaction_id)

    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(txn, field, value)

    await session.flush()
    await session.refresh(txn)
    await session.refresh(txn, ["category", "allocations"])
    # Re-embed if any of the embedded-text fields changed
    if update_data.keys() & {
        "merchant_name", "description", "category_id",
        "transaction_type", "payment_method",
    }:
        await _embed_transaction(session, txn.id)
    return _to_response(txn)


async def delete_transaction(
    session: AsyncSession, user_id: uuid.UUID, transaction_id: uuid.UUID
) -> None:
    txn = await _get_transaction_or_404(session, user_id, transaction_id)

    # Reverse the balance impact
    account_result = await session.execute(
        select(Account).where(Account.id == txn.account_id)
    )
    account = account_result.scalar_one_or_none()
    if account:
        if txn.transaction_type == "expense":
            account.balance += txn.amount
        else:
            account.balance -= txn.amount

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
    return [_to_response(t) for t in transactions]


def _apply_filters(
    query: Select,
    category_id: uuid.UUID | None,
    transaction_type: str | None,
    payment_method: str | None,
    status: str | None,
    date_from: date | None,
    date_to: date | None,
    amount_min: float | None,
    amount_max: float | None,
    merchant: str | None,
    search: str | None,
) -> Select:
    if category_id:
        query = query.where(Transaction.category_id == category_id)
    if transaction_type:
        query = query.where(Transaction.transaction_type == transaction_type)
    if payment_method:
        query = query.where(Transaction.payment_method == payment_method)
    if status:
        query = query.where(Transaction.status == status)
    if date_from:
        query = query.where(func.date(Transaction.occurred_at) >= date_from)
    if date_to:
        query = query.where(func.date(Transaction.occurred_at) <= date_to)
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
    transactions: list[TransactionResponse],
) -> list[TransactionGroup]:
    groups: dict[date, list[TransactionResponse]] = {}
    for txn in transactions:
        d = txn.occurred_at.date()
        groups.setdefault(d, []).append(txn)

    today = date.today()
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


def _single_group(
    transactions: list[TransactionResponse],
) -> list[TransactionGroup]:
    if not transactions:
        return []
    return [
        TransactionGroup(
            date=date.today(),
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
