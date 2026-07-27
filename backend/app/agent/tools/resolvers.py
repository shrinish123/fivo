"""Shared hint→entity resolvers used by both read and write tools.

The planner speaks in names ("food", "HDFC") because that's what the user
said. These helpers turn a name hint into the real row. Kept in one place
so a read tool that filters by category and a write tool that pins one
resolve identically — divergence here shows up as "the agent found 3
transactions but proposed a budget on a different category".
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.category import Category


async def resolve_account(session: AsyncSession, user_id: uuid.UUID) -> Account | None:
    """Default account when the planner doesn't pin one explicitly."""
    stmt = (
        select(Account)
        .where(Account.user_id == user_id, Account.is_active.is_(True))
        .order_by(Account.is_primary.desc(), Account.created_at)
    )
    return (await session.execute(stmt)).scalars().first()


async def resolve_category(
    session: AsyncSession, user_id: uuid.UUID, hint: str | None
) -> Category | None:
    """Exact-then-substring name match over the user's + default categories.

    Mirrors the voice path's resolution so "food" lands on the same row
    whether the user typed it or said it.
    """
    if not hint:
        return None
    needle = hint.strip().lower()
    if not needle:
        return None
    stmt = select(Category).where((Category.user_id == user_id) | (Category.user_id.is_(None)))
    rows = (await session.execute(stmt)).scalars().all()
    for c in rows:
        if c.name.lower() == needle:
            return c
    for c in rows:
        if needle in c.name.lower() or c.name.lower() in needle:
            return c
    return None
