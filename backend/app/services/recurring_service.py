"""Recurring-transaction rules and materialization.

A `RecurringTransaction` is a template; the worker (or a lazy call from any
read endpoint) materializes it into ordinary `Transaction` rows whenever
`next_run_date <= today`.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import local_time
from app.core.exceptions import NotFoundError, ValidationError
from app.models.account import Account
from app.models.recurring import RecurringTransaction
from app.schemas.recurring import (
    RecurrenceFrequency,
    RecurringCreate,
    RecurringResponse,
    RecurringUpdate,
)
from app.schemas.transaction import (
    TransactionCreate,
    TransactionResponse,
    TransactionType,
)
from app.services import transaction_service

logger = logging.getLogger(__name__)


def _occurred_at_for(target_date: date, tz: ZoneInfo) -> datetime:
    """When a materialized transaction happened.

    A cycle due today (the user's today) happened now, so a "monthly 200
    Netflix" set up at 5:30 pm shows at 5:30 pm, not midnight. Any other
    cycle (catching up after a long absence, or a future-dated schedule)
    happened at midday on its own day in the user's timezone, so it lands
    on that day for them wherever they are.
    """
    now = datetime.now(UTC)
    if target_date == now.astimezone(tz).date():
        return now
    return datetime.combine(target_date, time(12), tzinfo=tz).astimezone(UTC)


def _advance(d: date, freq: str, interval: int = 1) -> date:
    step = max(1, int(interval))
    if freq == RecurrenceFrequency.DAILY:
        return d + timedelta(days=step)
    if freq == RecurrenceFrequency.WEEKLY:
        return d + timedelta(days=7 * step)
    if freq == RecurrenceFrequency.MONTHLY:
        # relativedelta handles month-end edge cases (Jan 31 -> Feb 28/29).
        return d + relativedelta(months=step)
    if freq == RecurrenceFrequency.YEARLY:
        return d + relativedelta(years=step)
    raise ValidationError(f"Unknown frequency: {freq}")


async def _pick_default_account(session: AsyncSession, user_id: uuid.UUID) -> Account | None:
    stmt = (
        select(Account)
        .where(Account.user_id == user_id, Account.is_active.is_(True))
        .order_by(Account.is_primary.desc(), Account.created_at)
    )
    return (await session.execute(stmt)).scalars().first()


async def create_recurring(
    session: AsyncSession,
    user_id: uuid.UUID,
    data: RecurringCreate,
) -> tuple[RecurringResponse, TransactionResponse | None]:
    """Create a recurring rule and (optionally) the first transaction.

    Returns the rule plus the first-occurrence transaction (or None when
    `log_first_occurrence` is False). The caller is responsible for committing
    the session.
    """
    tz = await local_time.tz_of(session, user_id)
    today = local_time.today_in(tz)
    start = data.start_date

    if data.end_date and data.end_date < start:
        raise ValidationError("end_date cannot be before start_date.")

    account_id = data.account_id
    if account_id is None:
        acct = await _pick_default_account(session, user_id)
        if acct is None:
            raise ValidationError("No active account to attach this rule to.")
        account_id = acct.id
    else:
        result = await session.execute(
            select(Account).where(
                Account.id == account_id,
                Account.user_id == user_id,
                Account.is_active.is_(True),
            )
        )
        if result.scalar_one_or_none() is None:
            raise NotFoundError("Account", str(account_id))

    rule = RecurringTransaction(
        user_id=user_id,
        account_id=account_id,
        merchant_name=data.merchant_name,
        category_id=data.category_id,
        amount=data.amount,
        transaction_type=data.transaction_type,
        payment_method=data.payment_method,
        description=data.description,
        frequency=data.frequency,
        interval=data.interval,
        start_date=start,
        end_date=data.end_date,
        next_run_date=start,
        last_run_date=None,
        is_active=True,
    )
    session.add(rule)
    await session.flush()

    # If the rule's first run is today or in the past, materialize that
    # occurrence inline so the caller gets the first transaction in the
    # same response. If start_date is in the future, defer to
    # materialize_due (which runs on every /transactions read).
    first_txn: TransactionResponse | None = None
    if start <= today:
        try:
            first_txn = await transaction_service.create_transaction(
                session,
                user_id,
                TransactionCreate(
                    account_id=account_id,
                    merchant_name=data.merchant_name,
                    category_id=data.category_id,
                    amount=data.amount,
                    transaction_type=data.transaction_type,
                    payment_method=data.payment_method,
                    description=data.description,
                    occurred_at=_occurred_at_for(start, tz),
                ),
                recurring_id=rule.id,
            )
            rule.last_run_date = start
            rule.next_run_date = _advance(start, data.frequency, data.interval)
            await session.flush()
        except Exception:  # noqa: BLE001
            logger.warning(
                "first-occurrence materialize failed for rule %s",
                rule.id,
                exc_info=True,
            )

    await session.refresh(rule)
    await session.refresh(rule, ["category"])
    return RecurringResponse.model_validate(rule), first_txn


async def list_recurring(session: AsyncSession, user_id: uuid.UUID) -> list[RecurringResponse]:
    stmt = (
        select(RecurringTransaction)
        .where(RecurringTransaction.user_id == user_id)
        .options(selectinload(RecurringTransaction.category))
        .order_by(
            RecurringTransaction.is_active.desc(),
            RecurringTransaction.next_run_date.asc(),
        )
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [RecurringResponse.model_validate(r) for r in rows]


async def update_recurring(
    session: AsyncSession,
    user_id: uuid.UUID,
    rule_id: uuid.UUID,
    data: RecurringUpdate,
) -> RecurringResponse:
    rule = await _get_rule_or_404(session, user_id, rule_id)
    payload = data.model_dump(exclude_unset=True)
    was_active = rule.is_active
    for k, v in payload.items():
        setattr(rule, k, v)

    # Reactivate clamp: if the rule was paused and is being turned back on,
    # snap next_run_date to today so the user isn't surprised by a stack of
    # back-dated catch-up transactions. (Past txns from while it was active
    # are untouched; we only adjust the *future* schedule.)
    if not was_active and rule.is_active:
        today = await local_time.today_of(session, user_id)
        if rule.next_run_date < today:
            rule.next_run_date = today

    await session.flush()
    await session.refresh(rule)
    await session.refresh(rule, ["category"])
    return RecurringResponse.model_validate(rule)


async def delete_recurring(session: AsyncSession, user_id: uuid.UUID, rule_id: uuid.UUID) -> None:
    rule = await _get_rule_or_404(session, user_id, rule_id)
    await session.delete(rule)
    await session.flush()


async def _get_rule_or_404(
    session: AsyncSession, user_id: uuid.UUID, rule_id: uuid.UUID
) -> RecurringTransaction:
    stmt = select(RecurringTransaction).where(
        RecurringTransaction.id == rule_id,
        RecurringTransaction.user_id == user_id,
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("RecurringTransaction", str(rule_id))
    return row


async def materialize_due(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    on: date | None = None,
) -> int:
    """Materialize the user's active rules whose next_run_date <= `on`
    (their own today by default). Idempotent; safe to call on every read.

    Returns the number of transactions created.
    """
    tz = await local_time.tz_of(session, user_id)
    target = on or local_time.today_in(tz)
    stmt = select(RecurringTransaction).where(
        RecurringTransaction.user_id == user_id,
        RecurringTransaction.is_active.is_(True),
        RecurringTransaction.next_run_date <= target,
    )

    rules = (await session.execute(stmt)).scalars().all()
    created = 0
    for rule in rules:
        # Catch up: a rule could be many cycles behind (user opened the app
        # after a long absence). Cap at 50 per call to avoid runaways.
        steps = 0
        while (
            rule.is_active
            and rule.next_run_date <= target
            and (rule.end_date is None or rule.next_run_date <= rule.end_date)
            and steps < 50
        ):
            try:
                ttype = TransactionType(rule.transaction_type)
            except ValueError:
                ttype = TransactionType.EXPENSE
            try:
                await transaction_service.create_transaction(
                    session,
                    rule.user_id,
                    TransactionCreate(
                        account_id=rule.account_id,
                        merchant_name=rule.merchant_name,
                        category_id=rule.category_id,
                        amount=rule.amount,
                        transaction_type=ttype,
                        payment_method=rule.payment_method,
                        description=rule.description,
                        occurred_at=_occurred_at_for(rule.next_run_date, tz),
                    ),
                    recurring_id=rule.id,
                )
                created += 1
            except Exception:  # noqa: BLE001
                logger.warning(
                    "materialize failed for rule %s @ %s",
                    rule.id,
                    rule.next_run_date,
                    exc_info=True,
                )
                # Don't loop forever on a broken rule.
                break

            rule.last_run_date = rule.next_run_date
            rule.next_run_date = _advance(rule.next_run_date, rule.frequency, rule.interval)
            steps += 1

        # Deactivate if past end_date
        if rule.end_date is not None and rule.next_run_date > rule.end_date:
            rule.is_active = False

    if created:
        await session.flush()
    return created
