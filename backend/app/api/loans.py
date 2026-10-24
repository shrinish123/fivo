import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.loan import LoanCreate, LoanPay, LoanResponse, LoanUpdate
from app.services import loan_service

router = APIRouter(prefix="/loans", tags=["loans"])


@router.get("", response_model=list[LoanResponse])
async def list_loans(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[LoanResponse]:
    """Loans and credit cards, active first by next due date."""
    return await loan_service.list_loans(session, user)


@router.post("", response_model=LoanResponse, status_code=201)
async def create_loan(
    data: LoanCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> LoanResponse:
    return await loan_service.create_loan(session, user, data)


@router.patch("/{loan_id}", response_model=LoanResponse)
async def update_loan(
    loan_id: uuid.UUID,
    data: LoanUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> LoanResponse:
    return await loan_service.update_loan(session, user, loan_id, data)


@router.delete("/{loan_id}", response_model=MessageResponse)
async def delete_loan(
    loan_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await loan_service.delete_loan(session, user, loan_id)
    return MessageResponse(message="Loan deleted")


@router.post("/{loan_id}/pay", response_model=LoanResponse)
async def pay_installment(
    loan_id: uuid.UUID,
    data: LoanPay,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> LoanResponse:
    """Mark the next installment paid (posts an expense, moves the due date)."""
    return await loan_service.pay(session, user, loan_id, data)
