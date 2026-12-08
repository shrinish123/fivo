"""Distribute a transaction's budget impact across months.

The source transaction is left intact (amount, date, balance impact). We
only create per-month `TransactionAllocation` rows that analytics queries
sum in place of the source amount when present.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from dateutil.relativedelta import relativedelta
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.models.transaction import Transaction
from app.models.transaction_allocation import TransactionAllocation
from app.schemas.transaction import (
    TransactionAllocationItem,
    TransactionDistributionRequest,
    TransactionDistributionResponse,
)


def _first_of_month(d: date) -> date:
    return d.replace(day=1)


def _last_of_month(d: date) -> date:
    """Last calendar day of d's month."""
    return _first_of_month(d) + relativedelta(months=1, days=-1)


async def _get_transaction(
    session: AsyncSession, user_id: uuid.UUID, txn_id: uuid.UUID
) -> Transaction:
    stmt = select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user_id)
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Transaction", str(txn_id))
    return row


async def set_distribution(
    session: AsyncSession,
    user_id: uuid.UUID,
    txn_id: uuid.UUID,
    data: TransactionDistributionRequest,
) -> Transaction:
    """Replace-style: drops any existing allocations on this txn and creates
    N new even-split rows. Rounding remainder goes to the LAST month so the
    allocations always sum to exactly the source amount."""
    txn = await _get_transaction(session, user_id, txn_id)

    # Recurring-derived txns are already "distributed" by their rule firing
    # each cycle. Layering another distribution on top is incoherent.
    if txn.recurring_transaction_id is not None:
        raise ValidationError(
            "This transaction came from a recurring rule and is already "
            "distributed cycle by cycle. Edit the recurring rule instead."
        )

    total = Decimal(str(txn.amount))
    months = data.months
    if total <= 0:
        raise ValidationError("Transaction amount must be positive to distribute.")
    if months < 1:
        raise ValidationError("months must be at least 1.")

    start = _first_of_month(data.start_month)

    # Even split, rounded to 2 dp. Push any rounding leftover into the last
    # bucket so the allocations sum exactly back to total.
    per_month = (total / months).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    last_amount = total - per_month * (months - 1)

    # Drop existing allocations on this txn.
    await session.execute(
        delete(TransactionAllocation).where(TransactionAllocation.transaction_id == txn_id)
    )

    for i in range(months):
        ps = start + relativedelta(months=i)
        pe = _last_of_month(ps)
        amt = last_amount if i == months - 1 else per_month
        session.add(
            TransactionAllocation(
                transaction_id=txn_id,
                period_start=ps,
                period_end=pe,
                amount=amt,
            )
        )
    await session.flush()
    # Re-load so the returned txn carries the new allocations.
    await session.refresh(txn, ["allocations"])
    return txn


async def clear_distribution(
    session: AsyncSession, user_id: uuid.UUID, txn_id: uuid.UUID
) -> Transaction:
    txn = await _get_transaction(session, user_id, txn_id)
    await session.execute(
        delete(TransactionAllocation).where(TransactionAllocation.transaction_id == txn_id)
    )
    await session.flush()
    await session.refresh(txn, ["allocations"])
    return txn


def build_distribution_summary(
    allocations: list[TransactionAllocation], today: date
) -> TransactionDistributionResponse | None:
    """Compose the response payload from a txn's allocations. Returns None
    when there are no allocations (i.e. the txn is not distributed).
    ``today`` is the user's own date: a month's slice is projected until
    that month has started for them."""
    if not allocations:
        return None
    items = [
        TransactionAllocationItem(
            id=a.id,
            period_start=a.period_start,
            period_end=a.period_end,
            amount=Decimal(str(a.amount)),
            is_projected=a.period_start > today,
        )
        for a in sorted(allocations, key=lambda x: x.period_start)
    ]
    return TransactionDistributionResponse(
        months=len(items),
        start_month=items[0].period_start,
        end_month=items[-1].period_start,
        allocations=items,
    )
