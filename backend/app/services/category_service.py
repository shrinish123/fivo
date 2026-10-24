import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.models.category import Category
from app.schemas.category import CategoryCreate, CategoryResponse, CategoryUpdate

DEFAULT_CATEGORIES = [
    {"name": "Housing", "icon": "home", "color": "#6BD8CB"},
    {"name": "Food & Dining", "icon": "restaurant", "color": "#FFB59A"},
    {"name": "Shopping", "icon": "shopping_bag", "color": "#A6CFC8"},
    {"name": "Transport", "icon": "directions_car", "color": "#BCC9C6"},
    {"name": "Entertainment", "icon": "movie", "color": "#E4E1E9"},
    {"name": "Subscriptions", "icon": "subscriptions", "color": "#879391"},
    {"name": "Utilities", "icon": "bolt", "color": "#3D4947"},
    {"name": "Income", "icon": "account_balance", "color": "#29A195"},
    {"name": "Savings", "icon": "savings", "color": "#003732"},
    {"name": "Investments", "icon": "trending_up", "color": "#6BD8CB"},
    {"name": "Health", "icon": "favorite", "color": "#FFB4AB"},
    {"name": "Education", "icon": "school", "color": "#A6CFC8"},
    {"name": "Travel", "icon": "flight", "color": "#FFB59A"},
    {"name": "Gifts", "icon": "redeem", "color": "#E4E1E9"},
    {"name": "Loans & EMIs", "icon": "payments", "color": "#FFB4AB"},
    {"name": "Other", "icon": "category", "color": "#879391"},
]


async def list_categories(session: AsyncSession, user_id: uuid.UUID) -> list[CategoryResponse]:
    result = await session.execute(
        select(Category)
        .where(or_(Category.user_id == user_id, Category.user_id.is_(None)))
        .order_by(Category.is_default.desc(), Category.name)
    )
    categories = result.scalars().all()
    return [CategoryResponse.model_validate(c) for c in categories]


async def create_category(
    session: AsyncSession, user_id: uuid.UUID, data: CategoryCreate
) -> CategoryResponse:
    existing = await session.execute(
        select(Category).where(
            Category.name == data.name,
            or_(Category.user_id == user_id, Category.user_id.is_(None)),
        )
    )
    if existing.scalar_one_or_none():
        raise ConflictError(f"Category '{data.name}' already exists")

    category = Category(user_id=user_id, **data.model_dump())
    session.add(category)
    await session.flush()
    return CategoryResponse.model_validate(category)


async def update_category(
    session: AsyncSession,
    user_id: uuid.UUID,
    category_id: uuid.UUID,
    data: CategoryUpdate,
) -> CategoryResponse:
    category = await _get_category_or_404(session, user_id, category_id)

    if category.is_default:
        raise ForbiddenError("Cannot modify default categories")

    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(category, field, value)

    await session.flush()
    await session.refresh(category)
    return CategoryResponse.model_validate(category)


async def delete_category(
    session: AsyncSession, user_id: uuid.UUID, category_id: uuid.UUID
) -> None:
    category = await _get_category_or_404(session, user_id, category_id)

    if category.is_default:
        raise ForbiddenError("Cannot delete default categories")

    await session.delete(category)
    await session.flush()


async def seed_default_categories(session: AsyncSession) -> None:
    existing = await session.execute(
        select(Category).where(Category.is_default.is_(True)).limit(1)
    )
    if existing.scalar_one_or_none():
        return

    for cat_data in DEFAULT_CATEGORIES:
        category = Category(
            user_id=None,
            is_default=True,
            **cat_data,
        )
        session.add(category)

    await session.flush()


async def _get_category_or_404(
    session: AsyncSession, user_id: uuid.UUID, category_id: uuid.UUID
) -> Category:
    result = await session.execute(
        select(Category).where(
            Category.id == category_id,
            or_(Category.user_id == user_id, Category.user_id.is_(None)),
        )
    )
    category = result.scalar_one_or_none()
    if not category:
        raise NotFoundError("Category", str(category_id))
    return category
