"""Celery application + task wrappers.

The app is configured eagerly so importing this module never blocks on the
broker. Tasks fall back to inline execution when `FIVO_CELERY_EAGER=1`
(handy for tests and local one-shots).
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import Coroutine
from typing import Any

from celery import Celery

from app.config import settings

celery_app = Celery(
    "fivo",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.tasks.celery_app"],
)
celery_app.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_default_queue="fivo",
    task_routes={
        "fivo.index_transaction": {"queue": "fivo"},
        "fivo.reindex_user": {"queue": "fivo"},
        "fivo.regenerate_insights": {"queue": "fivo"},
        "fivo.expire_agent_proposals": {"queue": "fivo"},
    },
    task_always_eager=os.environ.get("FIVO_CELERY_EAGER") == "1",
    # Nightly cleanup: flip stale 'proposed' agent proposals to 'expired'.
    # 02:30 UTC keeps us well clear of the daily recurring-materialize tick.
    beat_schedule={
        "expire-agent-proposals-nightly": {
            "task": "fivo.expire_agent_proposals",
            "schedule": 24 * 60 * 60,  # seconds
            "options": {"queue": "fivo"},
        },
    },
)


def _run_sync[T](coro: Coroutine[Any, Any, T]) -> T:
    """Run an async coroutine to completion inside a Celery task body.

    Generic in the coroutine's result so each task keeps its own return
    type instead of decaying to Any at the call site.
    """
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            raise RuntimeError("loop already running")
    except RuntimeError:
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()
    return loop.run_until_complete(coro)


@celery_app.task(name="fivo.index_transaction")
def index_transaction_task(transaction_id: str) -> bool:
    from app.core.database import async_session_factory
    from app.rag import indexer

    async def _do() -> bool:
        async with async_session_factory() as session:
            ok = await indexer.index_transaction(session, uuid.UUID(transaction_id))
            await session.commit()
            return ok

    return _run_sync(_do())


@celery_app.task(name="fivo.reindex_user")
def reindex_user_task(user_id: str, limit: int | None = None) -> int:
    from app.core.database import async_session_factory
    from app.rag import indexer

    async def _do() -> int:
        async with async_session_factory() as session:
            return await indexer.index_user_transactions(session, uuid.UUID(user_id), limit=limit)

    return _run_sync(_do())


@celery_app.task(name="fivo.regenerate_insights")
def regenerate_insights_task(user_id: str, month: str | None = None) -> int:
    from app.core.database import async_session_factory
    from app.services import insight_service

    async def _do() -> int:
        async with async_session_factory() as session:
            items = await insight_service.generate_for_user(
                session, uuid.UUID(user_id), month=month
            )
            return len(items)

    return _run_sync(_do())


@celery_app.task(name="fivo.expire_agent_proposals")
def expire_agent_proposals_task() -> int:
    """Nightly sweep: flip status='proposed' AND expires_at < now() to
    'expired'. Returns the count of rows flipped."""
    from app.core.database import async_session_factory
    from app.services import agent_service

    async def _do() -> int:
        async with async_session_factory() as session:
            return await agent_service.expire_stale_proposals(session)

    return _run_sync(_do())
