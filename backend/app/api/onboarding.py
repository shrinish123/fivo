from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.onboarding import (
    BudgetOverallProgressResponse,
    OnboardingCompleteRequest,
)
from app.schemas.user import UserResponse
from app.services import onboarding_service

router = APIRouter(prefix="/onboarding", tags=["onboarding"])


@router.post("/complete", response_model=UserResponse)
async def complete_onboarding(
    data: OnboardingCompleteRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> UserResponse:
    """Apply the onboarding modal's choices. Idempotent — submitting again
    just updates whatever was passed (currency only if no txns)."""
    updated = await onboarding_service.complete(session, user.id, data)
    return UserResponse.model_validate(updated)


budget_router = APIRouter(prefix="/budgets", tags=["budgets"])


@budget_router.get(
    "/overall-progress", response_model=BudgetOverallProgressResponse
)
async def overall_budget_progress(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> BudgetOverallProgressResponse:
    """Dashboard widget data: the user's active overall monthly budget +
    this month's expense + remaining / utilization."""
    return await onboarding_service.overall_budget_progress(session, user.id)
