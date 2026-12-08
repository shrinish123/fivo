import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import local_time
from app.core.database import get_session
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.transaction import (
    TransactionCreate,
    TransactionDistributionRequest,
    TransactionListResponse,
    TransactionResponse,
    TransactionUpdate,
)
from app.services import (
    distribution_service,
    recurring_service,
    transaction_service,
)
from app.services.transaction_service import _to_response

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.get("", response_model=TransactionListResponse)
async def list_transactions(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    category_id: uuid.UUID | None = None,
    transaction_type: str | None = None,
    payment_method: str | None = None,
    status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    amount_min: float | None = None,
    amount_max: float | None = None,
    merchant: str | None = None,
    search: str | None = Query(None, alias="q"),
    sort_by: str = Query("occurred_at", pattern="^(occurred_at|amount|merchant_name)$"),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
    group_by: str | None = Query(None, pattern="^(date)$"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TransactionListResponse:
    # Materialize due recurring rules first so the list reflects them.
    await recurring_service.materialize_due(session, user.id)
    return await transaction_service.list_transactions(
        session,
        user.id,
        page=page,
        per_page=per_page,
        category_id=category_id,
        transaction_type=transaction_type,
        payment_method=payment_method,
        status=status,
        date_from=date_from,
        date_to=date_to,
        amount_min=amount_min,
        amount_max=amount_max,
        merchant=merchant,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        group_by_date=group_by == "date",
    )


@router.get("/recent", response_model=list[TransactionResponse])
async def get_recent(
    limit: int = Query(10, ge=1, le=50),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[TransactionResponse]:
    return await transaction_service.get_recent_transactions(session, user.id, limit)


@router.post("", response_model=TransactionResponse, status_code=201)
async def create_transaction(
    data: TransactionCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TransactionResponse:
    return await transaction_service.create_transaction(session, user.id, data)


@router.get("/{transaction_id}", response_model=TransactionResponse)
async def get_transaction(
    transaction_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TransactionResponse:
    return await transaction_service.get_transaction(session, user.id, transaction_id)


@router.patch("/{transaction_id}", response_model=TransactionResponse)
async def update_transaction(
    transaction_id: uuid.UUID,
    data: TransactionUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TransactionResponse:
    return await transaction_service.update_transaction(session, user.id, transaction_id, data)


@router.delete("/{transaction_id}", response_model=MessageResponse)
async def delete_transaction(
    transaction_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await transaction_service.delete_transaction(session, user.id, transaction_id)
    return MessageResponse(message="Transaction deleted")


# --- Distribution: spread one txn's budget impact across N months ---


@router.put("/{transaction_id}/distribution", response_model=TransactionResponse)
async def set_transaction_distribution(
    transaction_id: uuid.UUID,
    data: TransactionDistributionRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TransactionResponse:
    """Distribute this transaction's budget impact across N consecutive
    months starting from `start_month`. Replace-style: any existing
    distribution is wiped and rebuilt. Rejects recurring-derived txns."""
    txn = await distribution_service.set_distribution(session, user.id, transaction_id, data)
    return _to_response(txn, local_time.user_tz(user))


@router.delete("/{transaction_id}/distribution", response_model=TransactionResponse)
async def clear_transaction_distribution(
    transaction_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TransactionResponse:
    """Remove this transaction's distribution; reverts to single-month
    budget impact in the month it occurred."""
    txn = await distribution_service.clear_distribution(session, user.id, transaction_id)
    return _to_response(txn, local_time.user_tz(user))
