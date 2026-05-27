import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.account import Account
from app.schemas.account import (
    AccountCreate,
    AccountResponse,
    AccountSummaryResponse,
    AccountUpdate,
)


async def list_accounts(
    session: AsyncSession, user_id: uuid.UUID
) -> list[AccountResponse]:
    result = await session.execute(
        select(Account)
        .where(Account.user_id == user_id, Account.is_active.is_(True))
        .order_by(Account.is_primary.desc(), Account.created_at)
    )
    accounts = result.scalars().all()
    return [AccountResponse.model_validate(a) for a in accounts]


async def get_account(
    session: AsyncSession, user_id: uuid.UUID, account_id: uuid.UUID
) -> AccountResponse:
    account = await _get_account_or_404(session, user_id, account_id)
    return AccountResponse.model_validate(account)


async def create_account(
    session: AsyncSession, user_id: uuid.UUID, data: AccountCreate
) -> AccountResponse:
    if data.is_primary:
        await _unset_primary(session, user_id)

    account = Account(user_id=user_id, **data.model_dump())
    session.add(account)
    await session.flush()
    return AccountResponse.model_validate(account)


async def update_account(
    session: AsyncSession,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
    data: AccountUpdate,
) -> AccountResponse:
    account = await _get_account_or_404(session, user_id, account_id)
    update_data = data.model_dump(exclude_unset=True)

    if update_data.get("is_primary"):
        await _unset_primary(session, user_id)

    for field, value in update_data.items():
        setattr(account, field, value)

    await session.flush()
    await session.refresh(account)
    return AccountResponse.model_validate(account)


async def delete_account(
    session: AsyncSession, user_id: uuid.UUID, account_id: uuid.UUID
) -> None:
    account = await _get_account_or_404(session, user_id, account_id)
    account.is_active = False
    await session.flush()


async def get_account_summary(
    session: AsyncSession, user_id: uuid.UUID
) -> AccountSummaryResponse:
    result = await session.execute(
        select(Account)
        .where(Account.user_id == user_id, Account.is_active.is_(True))
        .order_by(Account.is_primary.desc(), Account.created_at)
    )
    accounts = result.scalars().all()

    total_result = await session.execute(
        select(func.coalesce(func.sum(Account.balance), 0))
        .where(Account.user_id == user_id, Account.is_active.is_(True))
    )
    total_balance = total_result.scalar() or Decimal("0.00")

    # Single-currency mode (per-user). The summary currency is the primary
    # account's currency; if no primary exists, fall back to the first
    # account, then to a sensible default. This used to be hardcoded "USD",
    # which is exactly the bug shrinish hit when his account was on INR.
    summary_currency = accounts[0].currency if accounts else "USD"
    return AccountSummaryResponse(
        total_balance=total_balance,
        total_accounts=len(accounts),
        currency=summary_currency,
        accounts=[AccountResponse.model_validate(a) for a in accounts],
    )


async def _get_account_or_404(
    session: AsyncSession, user_id: uuid.UUID, account_id: uuid.UUID
) -> Account:
    result = await session.execute(
        select(Account).where(
            Account.id == account_id,
            Account.user_id == user_id,
            Account.is_active.is_(True),
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise NotFoundError("Account", str(account_id))
    return account


async def _unset_primary(session: AsyncSession, user_id: uuid.UUID) -> None:
    result = await session.execute(
        select(Account).where(
            Account.user_id == user_id,
            Account.is_primary.is_(True),
        )
    )
    for account in result.scalars().all():
        account.is_primary = False
