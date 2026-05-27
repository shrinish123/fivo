import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.budget import (
    BudgetCreate,
    BudgetOverviewResponse,
    BudgetResponse,
    BudgetUpdate,
    BudgetWithActualResponse,
)
from app.schemas.common import MessageResponse
from app.services import budget_service

router = APIRouter(prefix="/budgets", tags=["budgets"])


@router.get("", response_model=list[BudgetResponse])
async def list_budgets(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[BudgetResponse]:
    return await budget_service.list_budgets(session, user.id)


@router.get("/overview", response_model=BudgetOverviewResponse)
async def get_overview(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> BudgetOverviewResponse:
    return await budget_service.get_budget_overview(session, user.id)


@router.post("", response_model=BudgetResponse, status_code=201)
async def create_budget(
    data: BudgetCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> BudgetResponse:
    return await budget_service.create_budget(session, user.id, data)


@router.get("/{budget_id}", response_model=BudgetWithActualResponse)
async def get_budget(
    budget_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> BudgetWithActualResponse:
    return await budget_service.get_budget(session, user.id, budget_id)


@router.patch("/{budget_id}", response_model=BudgetResponse)
async def update_budget(
    budget_id: uuid.UUID,
    data: BudgetUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> BudgetResponse:
    return await budget_service.update_budget(session, user.id, budget_id, data)


@router.delete("/{budget_id}", response_model=MessageResponse)
async def delete_budget(
    budget_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await budget_service.delete_budget(session, user.id, budget_id)
    return MessageResponse(message="Budget deactivated")
