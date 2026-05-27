"""Vector-similarity retrieval over transaction embeddings."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.models.embedding import TransactionEmbedding
from app.models.transaction import Transaction
from app.rag import embeddings


@dataclass(slots=True)
class Hit:
    transaction_id: uuid.UUID
    distance: float
    text: str
    merchant: str
    amount: float
    category: str | None
    transaction_type: str
    occurred_at: str


async def similar_transactions(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    query: str,
    k: int = 5,
) -> list[Hit]:
    """Top-k most similar transactions to `query` for this user.

    Uses pgvector's cosine-distance operator (<=>). Lower distance is closer.
    """
    if not query.strip() or k <= 0:
        return []

    vec = embeddings.embed(query)
    distance = TransactionEmbedding.embedding.cosine_distance(vec).label("distance")

    stmt = (
        select(TransactionEmbedding, distance, Transaction)
        .join(Transaction, Transaction.id == TransactionEmbedding.transaction_id)
        .options(joinedload(Transaction.category))
        .where(TransactionEmbedding.user_id == user_id)
        .order_by(distance)
        .limit(k)
    )
    rows = (await session.execute(stmt)).all()

    out: list[Hit] = []
    for emb, d, txn in rows:
        out.append(
            Hit(
                transaction_id=emb.transaction_id,
                distance=float(d),
                text=emb.text,
                merchant=txn.merchant_name,
                amount=float(txn.amount),
                category=(txn.category.name if txn.category else None),
                transaction_type=txn.transaction_type,
                occurred_at=txn.occurred_at.isoformat(),
            )
        )
    return out


def format_context_block(hits: list[Hit]) -> str:
    """Render a compact, LLM-friendly context block for retrieved transactions."""
    if not hits:
        return ""
    lines = ["Relevant recent transactions for this user:"]
    for h in hits:
        sign = "-" if h.transaction_type == "expense" else "+"
        cat = h.category or "Uncategorized"
        lines.append(
            f"- {h.occurred_at[:10]} {sign}${h.amount:.2f} {h.merchant} [{cat}]"
        )
    return "\n".join(lines)
