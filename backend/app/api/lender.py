import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.dependencies import get_current_user
from app.models.user import User
from app.services import lender_service

router = APIRouter(tags=["lender"])


class FlagOut(BaseModel):
    code: str
    label: str
    severity: Literal["high", "medium", "info"]


class PromiseOut(BaseModel):
    intent: Literal["will_pay", "partial", "cannot"]
    amount: float | None
    pay_by: date | None
    reason: str | None


class DueOut(BaseModel):
    name: str
    kind: str
    amount_due: float
    frequency: str
    next_due_date: date
    status: str
    days_until_due: int
    promise: PromiseOut | None


class BorrowerRow(BaseModel):
    user_id: uuid.UUID
    name: str
    income_week: float
    spend_week: float
    checkins: int
    checkins_expected: int
    last_checkin: date | None
    emi_month: int
    emi_ratio: float | None
    dues: list[DueOut]
    flags: list[FlagOut]
    risk: int


class LenderOut(BaseModel):
    name: str
    branch: str | None
    is_demo: bool


class Kpis(BaseModel):
    enrolled: int
    invited: int
    checkin_rate: float | None
    flagged: int
    avg_emi_ratio: float | None
    due_this_week: int


class PortfolioResponse(BaseModel):
    lender: LenderOut
    kpis: Kpis
    borrowers: list[BorrowerRow]


class WeekOut(BaseModel):
    start: date
    end: date
    income: float
    spend: float


class DayOut(BaseModel):
    date: date
    status: str


class PaymentOut(BaseModel):
    loan: str
    amount: float
    due_date: date
    paid_on: date
    late_days: int


class BorrowerDetailResponse(BorrowerRow):
    consented_at: datetime | None
    weeks: list[WeekOut]
    checkin_days: list[DayOut]
    payments: list[PaymentOut]


class InviteRequest(BaseModel):
    phone: str = Field(min_length=8, max_length=20)


class LinkOut(BaseModel):
    id: uuid.UUID
    lender: str
    branch: str | None
    status: Literal["invited", "active", "revoked"]
    consented_at: datetime | None


class ShareRequest(BaseModel):
    share: bool


@router.get("/lender/portfolio", response_model=PortfolioResponse)
async def lender_portfolio(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PortfolioResponse:
    """The early-warning board: borrowers sharing with this lender, riskiest
    first. Aggregates only — never individual transactions."""
    return PortfolioResponse.model_validate(await lender_service.portfolio(session, user))


@router.get("/lender/borrowers/{borrower_id}", response_model=BorrowerDetailResponse)
async def lender_borrower(
    borrower_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> BorrowerDetailResponse:
    return BorrowerDetailResponse.model_validate(
        await lender_service.borrower_detail(session, user, borrower_id)
    )


@router.post("/lender/invite")
async def lender_invite(
    data: InviteRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    """Ask a Fivo user (by phone) to share their weekly totals."""
    return await lender_service.invite(session, user, data.phone)


@router.get("/sharing", response_model=list[LinkOut])
async def my_sharing(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[LinkOut]:
    """Lenders that asked to see (or see) this borrower's weekly totals."""
    return [LinkOut.model_validate(x) for x in await lender_service.my_lenders(session, user)]


@router.post("/sharing/{link_id}", response_model=list[LinkOut])
async def set_sharing(
    link_id: uuid.UUID,
    data: ShareRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[LinkOut]:
    """Consent (share=true) or stop sharing (false)."""
    return [
        LinkOut.model_validate(x)
        for x in await lender_service.set_sharing(session, user, link_id, data.share)
    ]
