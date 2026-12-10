import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import local_time
from app.core.database import get_session
from app.core.exceptions import ValidationError
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.analytics import (
    BudgetContributionsResponse,
    BudgetVsActualResponse,
    CategoryBreakdownResponse,
    DailySpendResponse,
    MonthlySummaryResponse,
    TrendResponse,
)
from app.services import analytics_service

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _month(user: User, month: str | None) -> str:
    """The month asked for, or the one the user is in now."""
    return month or local_time.local_now(user).strftime("%Y-%m")


@router.get("/summary", response_model=MonthlySummaryResponse)
async def get_summary(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MonthlySummaryResponse:
    try:
        return await analytics_service.monthly_summary(session, user.id, month=_month(user, month))
    except ValueError as exc:
        raise ValidationError(str(exc)) from None


@router.get("/daily", response_model=DailySpendResponse)
async def get_daily(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> DailySpendResponse:
    try:
        return await analytics_service.daily_spend(session, user, month=_month(user, month))
    except (ValueError, OverflowError) as exc:  # Overflow: a month before year 1's
        raise ValidationError(str(exc)) from None


@router.get("/categories", response_model=CategoryBreakdownResponse)
async def get_category_breakdown(
    date_from: date,
    date_to: date,
    transaction_type: str = Query("expense", pattern=r"^(expense|income)$"),
    limit: int = Query(10, ge=1, le=50),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CategoryBreakdownResponse:
    if date_to < date_from:
        raise ValidationError("date_to must be on or after date_from")
    return await analytics_service.category_breakdown(
        session,
        user.id,
        date_from=date_from,
        date_to=date_to,
        transaction_type=transaction_type,
        limit=limit,
    )


@router.get("/trend", response_model=TrendResponse)
async def get_trend(
    months: int = Query(6, ge=1, le=24),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TrendResponse:
    return await analytics_service.spending_trend(session, user.id, months=months)


@router.get("/budgets", response_model=BudgetVsActualResponse)
async def get_budget_vs_actual(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> BudgetVsActualResponse:
    try:
        return await analytics_service.budget_vs_actual(
            session, user.id, month=_month(user, month)
        )
    except ValueError as exc:
        raise ValidationError(str(exc)) from None


@router.get("/budgets/contributions", response_model=BudgetContributionsResponse)
async def get_budget_contributions(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    # Empty string / omitted => Overall (cross-category) budget.
    category_id: uuid.UUID | None = None,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> BudgetContributionsResponse:
    """List the transactions / distribution slices that make up a specific
    budget bar for the requested month. Used by the Budget vs Actual UI
    when the user expands a row to see what's eating their budget."""
    try:
        return await analytics_service.budget_contributions(
            session, user.id, month=_month(user, month), category_id=category_id
        )
    except ValueError as exc:
        raise ValidationError(str(exc)) from None
