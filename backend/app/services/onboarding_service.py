import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import local_time
from app.core.exceptions import ValidationError
from app.models.account import Account
from app.models.budget import Budget
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.onboarding import (
    BudgetOverallProgressResponse,
    OnboardingCompleteRequest,
)


async def _user_has_transactions(session: AsyncSession, user_id: uuid.UUID) -> bool:
    result = await session.execute(
        select(func.count(Transaction.id)).where(Transaction.user_id == user_id)
    )
    return (result.scalar() or 0) > 0


async def complete(
    session: AsyncSession, user_id: uuid.UUID, data: OnboardingCompleteRequest
) -> User:
    """Apply onboarding choices to the user + primary account + budgets.

    - `preferred_currency` is applied only if the user has zero transactions
      (post-onboarding it becomes locked).
    - `opening_balance` overwrites the primary account's balance.
    - `monthly_budget_amount` upserts a single category_id=NULL Budget row
      for the user (the "overall monthly budget").
    """
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one()

    # Locate the primary (or first) active account
    account_q = (
        select(Account)
        .where(Account.user_id == user_id, Account.is_active.is_(True))
        .order_by(Account.is_primary.desc(), Account.created_at)
    )
    primary = (await session.execute(account_q)).scalars().first()
    if primary is None:
        raise ValidationError("No active account; cannot complete onboarding")

    if data.preferred_currency is not None:
        new_currency = data.preferred_currency.upper()
        is_change = new_currency != user.preferred_currency or new_currency != primary.currency
        # Only block when the value would actually change. Submitting the
        # SAME currency must be a no-op even if the user has txns — the
        # modal sends this field on every submit, so a strict block makes
        # onboarding impossible for users who already recorded a txn.
        if is_change:
            if await _user_has_transactions(session, user_id):
                raise ValidationError("Cannot change currency after recording transactions.")
            user.preferred_currency = new_currency
            primary.currency = new_currency

    if data.opening_balance is not None:
        primary.balance = data.opening_balance

    if data.monthly_budget_amount is not None:
        start = data.monthly_budget_start_date or local_time.local_now(user).date().replace(day=1)
        # Deactivate any previous overall monthly budget; create the new one.
        await session.execute(
            update(Budget)
            .where(
                Budget.user_id == user_id,
                Budget.category_id.is_(None),
                Budget.period == "monthly",
                Budget.is_active.is_(True),
            )
            .values(is_active=False)
        )
        session.add(
            Budget(
                user_id=user_id,
                category_id=None,
                amount=data.monthly_budget_amount,
                period="monthly",
                start_date=start,
                is_active=True,
            )
        )

    user.onboarded_at = datetime.now(UTC)
    await session.flush()
    await session.refresh(user)
    return user


async def overall_budget_progress(
    session: AsyncSession, user_id: uuid.UUID
) -> BudgetOverallProgressResponse:
    # User + primary account (for currency)
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one()
    primary = (
        (
            await session.execute(
                select(Account)
                .where(Account.user_id == user_id, Account.is_active.is_(True))
                .order_by(Account.is_primary.desc(), Account.created_at)
            )
        )
        .scalars()
        .first()
    )
    currency = primary.currency if primary else user.preferred_currency

    budget = (
        (
            await session.execute(
                select(Budget)
                .where(
                    Budget.user_id == user_id,
                    Budget.category_id.is_(None),
                    Budget.period == "monthly",
                    Budget.is_active.is_(True),
                )
                .order_by(Budget.start_date.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )

    if budget is None:
        return BudgetOverallProgressResponse(has_budget=False, currency=currency)

    # Current month expense total — uses effective amounts so a distributed
    # vacation's per-month chunk counts (not the full source amount).
    from app.services.analytics_service import effective_amounts

    tz = local_time.user_tz(user)
    month_start = local_time.today_in(tz).replace(day=1)
    eff = effective_amounts(user_id, tz)
    spent_q = select(func.coalesce(func.sum(eff.c.amount), 0)).where(
        eff.c.transaction_type == "expense",
        eff.c.status == "completed",
        eff.c.month_start == month_start,
    )
    spent = float((await session.execute(spent_q)).scalar() or Decimal("0"))
    amount = float(budget.amount)
    remaining = amount - spent
    util = (spent / amount * 100.0) if amount > 0 else 0.0

    return BudgetOverallProgressResponse(
        has_budget=True,
        amount=amount,
        spent=spent,
        remaining=remaining,
        utilization_pct=util,
        currency=currency,
        period=budget.period,
    )
