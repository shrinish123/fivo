import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.account import (
    AccountCreate,
    AccountResponse,
    AccountSummaryResponse,
    AccountUpdate,
)
from app.schemas.common import MessageResponse
from app.services import account_service, recurring_service

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.get("", response_model=list[AccountResponse])
async def list_accounts(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[AccountResponse]:
    return await account_service.list_accounts(session, user.id)


@router.get("/summary", response_model=AccountSummaryResponse)
async def get_summary(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AccountSummaryResponse:
    # Materialize any due recurring transactions before computing the summary
    # so the user sees an up-to-date balance on every dashboard load. Cheap
    # no-op when nothing is due.
    await recurring_service.materialize_due(session, user.id)
    return await account_service.get_account_summary(session, user.id)


@router.post("", response_model=AccountResponse, status_code=201)
async def create_account(
    data: AccountCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AccountResponse:
    return await account_service.create_account(session, user.id, data)


@router.get("/{account_id}", response_model=AccountResponse)
async def get_account(
    account_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AccountResponse:
    return await account_service.get_account(session, user.id, account_id)


@router.patch("/{account_id}", response_model=AccountResponse)
async def update_account(
    account_id: uuid.UUID,
    data: AccountUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AccountResponse:
    return await account_service.update_account(session, user.id, account_id, data)


@router.delete("/{account_id}", response_model=MessageResponse)
async def delete_account(
    account_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await account_service.delete_account(session, user.id, account_id)
    return MessageResponse(message="Account deactivated")
