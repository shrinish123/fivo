"""Which category a merchant's transactions go under.

Two sources, in order: what the user said outright ("from now on put
Swiggy under Food"), then how they last filed that merchant. A draft that
arrives with no category takes it, so the same shop isn't left
uncategorized every time.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.category import Category
from app.models.merchant_category import MerchantCategory
from app.models.transaction import Transaction


def key(merchant: str) -> str:
    """A merchant's name as it is matched: case and spacing don't count."""
    return " ".join(merchant.lower().split())


def _key_of(column: Any) -> Any:
    """:func:`key` in SQL, for a stored merchant name."""
    return func.lower(func.regexp_replace(func.btrim(column), r"\s+", " ", "g"))


async def category_for(
    session: AsyncSession, user_id: uuid.UUID, merchant: str, transaction_type: str
) -> Category | None:
    """The category a new transaction at ``merchant`` should take: the
    user's own rule, else the category of their latest one there of the
    same kind (a refund filed as income says nothing about an expense)."""
    merchant_key = key(merchant)
    if not merchant_key:
        return None
    ruled = (
        await session.execute(
            select(Category)
            .join(MerchantCategory, MerchantCategory.category_id == Category.id)
            .where(
                MerchantCategory.user_id == user_id,
                MerchantCategory.merchant_key == merchant_key,
            )
        )
    ).scalar_one_or_none()
    if ruled is not None:
        return ruled
    return (
        (
            await session.execute(
                select(Category)
                .join(Transaction, Transaction.category_id == Category.id)
                .where(
                    Transaction.user_id == user_id,
                    Transaction.transaction_type == transaction_type,
                    Transaction.status == "completed",
                    _key_of(Transaction.merchant_name) == merchant_key,
                )
                .order_by(Transaction.occurred_at.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )


async def always_file(
    session: AsyncSession, user_id: uuid.UUID, merchant: str, category: Category
) -> None:
    """From now on, ``merchant`` goes under ``category``."""
    await session.execute(
        insert(MerchantCategory)
        .values(
            user_id=user_id,
            merchant_key=key(merchant),
            merchant_name=" ".join(merchant.split()),
            category_id=category.id,
        )
        .on_conflict_do_update(
            constraint="uq_merchant_categories_user_merchant",
            set_={
                "category_id": category.id,
                "merchant_name": " ".join(merchant.split()),
                "updated_at": func.now(),
            },
        )
    )


async def stop_filing(session: AsyncSession, user_id: uuid.UUID, merchant: str) -> bool:
    """Drop the user's rule for ``merchant``; False if there was none."""
    row = (
        await session.execute(
            select(MerchantCategory).where(
                MerchantCategory.user_id == user_id,
                MerchantCategory.merchant_key == key(merchant),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return False
    await session.delete(row)
    await session.flush()
    return True


async def rules(session: AsyncSession, user_id: uuid.UUID) -> list[tuple[str, str]]:
    """The user's rules as (merchant, category name), oldest first."""
    rows = await session.execute(
        select(MerchantCategory.merchant_name, Category.name)
        .join(Category, Category.id == MerchantCategory.category_id)
        .where(MerchantCategory.user_id == user_id)
        .order_by(MerchantCategory.created_at)
    )
    return [(merchant, category) for merchant, category in rows.all()]


async def filed_elsewhere(
    session: AsyncSession, user_id: uuid.UUID, merchant: str, category: Category
) -> int:
    """How many of the user's transactions at ``merchant`` sit under some
    other category (or none)."""
    return int(
        (
            await session.execute(
                select(func.count())
                .select_from(Transaction)
                .where(
                    Transaction.user_id == user_id,
                    _key_of(Transaction.merchant_name) == key(merchant),
                    Transaction.category_id.is_distinct_from(category.id),
                )
            )
        ).scalar()
        or 0
    )
