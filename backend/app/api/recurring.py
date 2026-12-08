import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.recurring import (
    RecurringCreate,
    RecurringResponse,
    RecurringUpdate,
)
from app.services import recurring_service

router = APIRouter(prefix="/recurring", tags=["recurring"])


@router.get("", response_model=list[RecurringResponse])
async def list_rules(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[RecurringResponse]:
    return await recurring_service.list_recurring(session, user.id)


@router.post("", response_model=RecurringResponse, status_code=201)
async def create_rule(
    data: RecurringCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> RecurringResponse:
    rule, _ = await recurring_service.create_recurring(session, user.id, data)
    return rule


@router.patch("/{rule_id}", response_model=RecurringResponse)
async def update_rule(
    rule_id: uuid.UUID,
    data: RecurringUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> RecurringResponse:
    return await recurring_service.update_recurring(session, user.id, rule_id, data)


@router.delete("/{rule_id}", response_model=MessageResponse)
async def delete_rule(
    rule_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await recurring_service.delete_recurring(session, user.id, rule_id)
    return MessageResponse(message="Recurring rule deleted")


class RunDueResponse(MessageResponse):
    # How many transactions were added, for the page to say so.
    created: int


@router.post("/run-due", response_model=RunDueResponse)
async def run_due(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> RunDueResponse:
    """Manually trigger materialization for the current user. The same logic
    runs lazily on dashboard/transactions reads, but this is exposed for
    debugging and for the recurring-management UI's 'Run now' button."""
    created = await recurring_service.materialize_due(session, user.id)
    return RunDueResponse(message=f"Materialized {created} transaction(s)", created=created)
