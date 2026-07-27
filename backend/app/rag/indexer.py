"""Build/update transaction embeddings."""

from __future__ import annotations

import uuid
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.models.embedding import TransactionEmbedding
from app.models.transaction import Transaction
from app.rag import embeddings


def _text_for(t: Transaction) -> str:
    parts = [
        t.merchant_name or "",
        t.transaction_type,
        t.payment_method,
        (t.category.name if t.category else "uncategorized"),
        (t.description or ""),
    ]
    return " | ".join(p for p in parts if p)


async def index_transaction(session: AsyncSession, transaction_id: uuid.UUID) -> bool:
    """Upsert the embedding row for one transaction. Returns True on success."""
    result = await session.execute(
        select(Transaction)
        .options(joinedload(Transaction.category))
        .where(Transaction.id == transaction_id)
    )
    txn = result.scalar_one_or_none()
    if not txn:
        return False

    text = _text_for(txn)
    vec = embeddings.embed(text)
    model = embeddings.model_name()

    existing_q = await session.execute(
        select(TransactionEmbedding).where(TransactionEmbedding.transaction_id == txn.id)
    )
    existing = existing_q.scalar_one_or_none()
    if existing:
        existing.text = text
        existing.embedding = vec
        existing.model = model
    else:
        session.add(
            TransactionEmbedding(
                user_id=txn.user_id,
                transaction_id=txn.id,
                text=text,
                embedding=vec,
                model=model,
            )
        )
    await session.flush()
    return True


async def index_user_transactions(
    session: AsyncSession, user_id: uuid.UUID, *, limit: int | None = None
) -> int:
    """Re-index every transaction for one user. Returns how many were touched."""
    stmt = (
        select(Transaction.id)
        .where(Transaction.user_id == user_id)
        .order_by(Transaction.occurred_at.desc())
    )
    if limit:
        stmt = stmt.limit(limit)
    ids = [row[0] for row in (await session.execute(stmt)).all()]
    indexed = 0
    for tid in ids:
        if await index_transaction(session, tid):
            indexed += 1
    await session.commit()
    return indexed


async def remove_user_embeddings(session: AsyncSession, user_id: uuid.UUID) -> int:
    """Drop every embedding row owned by `user_id`. Returns rows deleted."""
    from sqlalchemy import delete

    # execute() is typed as returning Result, but a DML statement always
    # yields a CursorResult — which is where rowcount lives.
    res = cast(
        "CursorResult[Any]",
        await session.execute(
            delete(TransactionEmbedding).where(TransactionEmbedding.user_id == user_id)
        ),
    )
    await session.commit()
    return res.rowcount or 0


__all__ = (
    "index_transaction",
    "index_user_transactions",
    "remove_user_embeddings",
)
