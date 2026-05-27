import logging
import os

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.dependencies import get_current_user
from app.models.user import User
from app.rag import indexer, retriever
from app.schemas.rag import RagHit, RagReindexResponse, RagSearchResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/rag", tags=["rag"])


@router.get("/search", response_model=RagSearchResponse)
async def search(
    q: str = Query(..., min_length=1, max_length=200),
    k: int = Query(5, ge=1, le=20),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> RagSearchResponse:
    hits = await retriever.similar_transactions(session, user.id, query=q, k=k)
    return RagSearchResponse(
        query=q,
        hits=[
            RagHit(
                transaction_id=h.transaction_id,
                distance=h.distance,
                text=h.text,
                merchant=h.merchant,
                amount=h.amount,
                category=h.category,
                transaction_type=h.transaction_type,
                occurred_at=h.occurred_at,
            )
            for h in hits
        ],
    )


@router.post("/reindex", response_model=RagReindexResponse, status_code=202)
async def reindex(
    limit: int | None = Query(default=None, ge=1, le=5000),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> RagReindexResponse:
    """Re-embed the user's transactions. If Celery is wired up and eager mode
    is off, dispatches a task; otherwise indexes synchronously in-process."""
    eager = os.environ.get("FIVO_CELERY_EAGER") == "1"
    try:
        if not eager:
            from app.tasks.celery_app import reindex_user_task

            reindex_user_task.delay(str(user.id), limit)
            return RagReindexResponse(indexed=0, mode="queued")
    except Exception as exc:  # noqa: BLE001
        logger.warning("celery dispatch failed: %s; falling back to inline", exc)

    indexed = await indexer.index_user_transactions(session, user.id, limit=limit)
    return RagReindexResponse(indexed=indexed, mode="sync")
