import logging
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.insight import (
    GenerateInsightsRequest,
    InsightFeedResponse,
    InsightGenerationResponse,
    InsightListResponse,
    InsightResponse,
    InsightStatusUpdate,
)
from app.services import insight_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/insights", tags=["insights"])

# How fresh insights must be before we consider them stale and refresh in the
# background. Reads well as 6 hours for the "lazy + cache" UX.
INSIGHT_MAX_AGE_SECONDS = 6 * 60 * 60

# Insights written before the latest transaction change can be flat wrong
# ("no spending this month" above a fresh expense), so they're rebuilt
# inline — but at most this often, so a burst of logging costs one rebuild.
INSIGHT_REBUILD_AFTER_CHANGE_SECONDS = 60


@router.get("", response_model=InsightListResponse)
async def list_insights(
    status: str | None = Query(default=None, pattern=r"^(active|dismissed|executed)$"),
    limit: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> InsightListResponse:
    items = await insight_service.list_for_user(session, user.id, status=status, limit=limit)
    return InsightListResponse(items=items)


@router.get("/feed", response_model=InsightFeedResponse)
async def insights_feed(
    limit: int = Query(3, ge=1, le=10),
    max_age_seconds: int = Query(INSIGHT_MAX_AGE_SECONDS, ge=300, le=7 * 24 * 60 * 60),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> InsightFeedResponse:
    """Dashboard surface: returns the latest active insights and refreshes
    them lazily.

    - If the user has none: generate synchronously (first-visit experience).
    - If the freshest one is older than `max_age_seconds`: return what we have
      AND kick off a background regenerate via Celery. Next page load shows
      the fresh batch.
    - Otherwise: just return the cache. Zero LLM cost.
    """
    items = await insight_service.list_for_user(session, user.id, status="active", limit=limit)

    if not items:
        # No insights at all — first-visit. Generate inline so the user sees
        # SOMETHING on this very page load.
        generated = await insight_service.generate_for_user(session, user.id)
        return InsightFeedResponse(
            items=generated[:limit],
            age_seconds=0 if generated else None,
            refreshing=False,
        )

    newest = max(i.created_at for i in items)
    age = int((datetime.now(UTC) - newest).total_seconds())
    if age > INSIGHT_REBUILD_AFTER_CHANGE_SECONDS and (
        await insight_service.transactions_changed_since(session, user.id, newest)
    ):
        generated = await insight_service.generate_for_user(session, user.id)
        if generated:
            return InsightFeedResponse(items=generated[:limit], age_seconds=0, refreshing=False)
    refreshing = False
    if age > max_age_seconds:
        # Cache is stale. Kick the regen to Celery (silent — if the broker
        # isn't reachable, we fall back to inline so the user still sees
        # fresh content on the *next* visit).
        try:
            from app.tasks.celery_app import regenerate_insights_task

            regenerate_insights_task.delay(str(user.id))
            refreshing = True
        except Exception:
            logger.debug(
                "insights regen dispatch skipped — broker unavailable",
                exc_info=True,
            )

    return InsightFeedResponse(
        items=items,
        age_seconds=age,
        refreshing=refreshing,
    )


@router.post(
    "/generate",
    response_model=InsightGenerationResponse,
    status_code=201,
)
async def generate_insights(
    data: GenerateInsightsRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> InsightGenerationResponse:
    items = await insight_service.generate_for_user(session, user.id, month=data.month)
    return InsightGenerationResponse(generated=len(items), items=items)


@router.patch("/{insight_id}", response_model=InsightResponse)
async def update_insight_status(
    insight_id: uuid.UUID,
    data: InsightStatusUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> InsightResponse:
    return await insight_service.update_status(session, user.id, insight_id, data.status)
