from __future__ import annotations

import calendar
import uuid
from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, Uuid, and_, cast, column, func, or_, select, values
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import local_time
from app.core.exceptions import NotFoundError
from app.models.budget import Budget
from app.schemas.budget import (
    BudgetCreate,
    BudgetOverviewResponse,
    BudgetResponse,
    BudgetUpdate,
    BudgetWithActualResponse,
)
from app.schemas.category import CategoryResponse
from app.services import analytics_service


async def list_budgets(session: AsyncSession, user_id: uuid.UUID) -> list[BudgetResponse]:
    result = await session.execute(
        select(Budget)
        .where(Budget.user_id == user_id, Budget.is_active.is_(True))
        .options(selectinload(Budget.category))
        .order_by(Budget.created_at)
    )
    budgets = result.scalars().all()
    return [BudgetResponse.model_validate(b) for b in budgets]


async def get_budget(
    session: AsyncSession, user_id: uuid.UUID, budget_id: uuid.UUID
) -> BudgetWithActualResponse:
    budget = await _get_budget_or_404(session, user_id, budget_id)
    actual = await _compute_actual_spending(session, user_id, budget)
    return _build_budget_with_actual(budget, actual)


async def create_budget(
    session: AsyncSession, user_id: uuid.UUID, data: BudgetCreate
) -> BudgetResponse:
    budget = Budget(user_id=user_id, **data.model_dump())
    session.add(budget)
    await session.flush()
    await session.refresh(budget, ["category"])
    return BudgetResponse.model_validate(budget)


async def update_budget(
    session: AsyncSession,
    user_id: uuid.UUID,
    budget_id: uuid.UUID,
    data: BudgetUpdate,
) -> BudgetResponse:
    budget = await _get_budget_or_404(session, user_id, budget_id)

    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(budget, field, value)

    await session.flush()
    # Full refresh picks up the server-side `updated_at` NOW(); second refresh
    # ensures the category relationship is loaded for the embedded response.
    await session.refresh(budget)
    await session.refresh(budget, ["category"])
    return BudgetResponse.model_validate(budget)


async def delete_budget(session: AsyncSession, user_id: uuid.UUID, budget_id: uuid.UUID) -> None:
    budget = await _get_budget_or_404(session, user_id, budget_id)
    budget.is_active = False
    await session.flush()


async def get_budget_overview(session: AsyncSession, user_id: uuid.UUID) -> BudgetOverviewResponse:
    result = await session.execute(
        select(Budget)
        .where(Budget.user_id == user_id, Budget.is_active.is_(True))
        .options(selectinload(Budget.category))
        .order_by(Budget.created_at)
    )
    budgets = result.scalars().all()

    items: list[BudgetWithActualResponse] = []
    total_allocated = Decimal("0.00")
    total_spent = Decimal("0.00")

    spent = await _actual_spending(session, user_id, budgets)
    for budget in budgets:
        actual = spent[budget.id]
        items.append(_build_budget_with_actual(budget, actual))
        total_allocated += Decimal(str(budget.amount))
        total_spent += actual

    overall_pct = (total_spent / total_allocated * 100) if total_allocated > 0 else Decimal("0.00")

    return BudgetOverviewResponse(
        budgets=items,
        total_allocated=total_allocated,
        total_spent=total_spent,
        overall_percentage=round(overall_pct, 1),
    )


def period_window(budget: Budget, today: date) -> tuple[date, date]:
    """The days a budget is counting right now: the calendar month, quarter
    or year that ``today`` falls in, cut to the budget's own start and end
    dates. A monthly budget set up in October starts from zero again on
    1 November."""
    if budget.period == "yearly":
        first, last = date(today.year, 1, 1), date(today.year, 12, 31)
    elif budget.period == "quarterly":
        opening = (today.month - 1) // 3 * 3 + 1
        closing = opening + 2
        first = date(today.year, opening, 1)
        last = date(today.year, closing, calendar.monthrange(today.year, closing)[1])
    else:
        first = today.replace(day=1)
        last = date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])
    return max(first, budget.start_date), min(last, budget.end_date or last)


async def _compute_actual_spending(
    session: AsyncSession, user_id: uuid.UUID, budget: Budget
) -> Decimal:
    """What has been spent against one budget in its current period."""
    return (await _actual_spending(session, user_id, [budget]))[budget.id]


async def _actual_spending(
    session: AsyncSession, user_id: uuid.UUID, budgets: Sequence[Budget]
) -> dict[uuid.UUID, Decimal]:
    """What has been spent against each budget in its current period, on
    the user's own calendar, in one query however many budgets there are.

    Counted the way the analytics do (completed expenses, a spread-out
    purchase by the slice that falls in each month), so the figure here and
    the budget bars agree. No category is the user's overall budget: it
    sums ALL expenses, not just the uncategorized ones.
    """
    spent = {budget.id: Decimal("0") for budget in budgets}
    if not budgets:
        return spent
    tz = await local_time.tz_of(session, user_id)
    today = local_time.today_in(tz)
    windows = values(
        column("budget_id", Uuid),
        column("category_id", Uuid),
        column("first_day", Date),
        column("last_day", Date),
        name="budget_windows",
    ).data([(b.id, b.category_id, *period_window(b, today)) for b in budgets])
    # Postgres types a VALUES column from its rows, and bound parameters
    # (or a NULL category) arrive untyped, so each column is cast back.
    category_id = cast(windows.c.category_id, Uuid)
    eff = analytics_service.effective_amounts(user_id, tz)
    query = (
        select(cast(windows.c.budget_id, Uuid), func.sum(eff.c.amount))
        .select_from(windows)
        .join(
            eff,
            and_(
                eff.c.effective_date >= cast(windows.c.first_day, Date),
                eff.c.effective_date <= cast(windows.c.last_day, Date),
                or_(category_id.is_(None), eff.c.category_id == category_id),
            ),
        )
        .where(eff.c.transaction_type == "expense", eff.c.status == "completed")
        .group_by(windows.c.budget_id)
    )
    for budget_id, amount in (await session.execute(query)).all():
        spent[budget_id] = Decimal(str(amount or 0))
    return spent


def _build_budget_with_actual(budget: Budget, actual: Decimal) -> BudgetWithActualResponse:
    allocated = Decimal(str(budget.amount))
    pct = (actual / allocated * 100) if allocated > 0 else Decimal("0.00")
    remaining = allocated - actual

    if pct >= 100:
        status = "exceeded"
    elif pct >= 80:
        status = "warning"
    else:
        status = "on_track"

    return BudgetWithActualResponse(
        id=budget.id,
        # None for the overall budget, which has no category row. Callers
        # render it as "Overall".
        category=(
            CategoryResponse.model_validate(budget.category)
            if budget.category is not None
            else None
        ),
        allocated=allocated,
        actual=actual,
        percentage_used=round(pct, 1),
        status=status,
        period=budget.period,
        remaining=remaining,
    )


async def _get_budget_or_404(
    session: AsyncSession, user_id: uuid.UUID, budget_id: uuid.UUID
) -> Budget:
    result = await session.execute(
        select(Budget)
        .where(
            Budget.id == budget_id,
            Budget.user_id == user_id,
            Budget.is_active.is_(True),
        )
        .options(selectinload(Budget.category))
    )
    budget = result.scalar_one_or_none()
    if not budget:
        raise NotFoundError("Budget", str(budget_id))
    return budget


def current_budget(rows: Sequence[Budget], period: str) -> Budget | None:
    """The budget row for a period among one category's rows: the active
    one, else the latest. The overall budget (no category) can have several
    rows for a period, since the unique key doesn't cover a NULL category."""
    matching = sorted(
        (b for b in rows if b.period == period),
        key=lambda b: (b.is_active, b.start_date, b.created_at),
        reverse=True,
    )
    return matching[0] if matching else None


async def category_budgets(
    session: AsyncSession, user_id: uuid.UUID, category_id: uuid.UUID | None
) -> Sequence[Budget]:
    """Every budget row, active or not, for a category (None: overall)."""
    return (
        (
            await session.execute(
                select(Budget).where(
                    Budget.user_id == user_id,
                    Budget.category_id == category_id
                    if category_id
                    else Budget.category_id.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )


async def set_budget(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    category_id: uuid.UUID | None,
    amount: Decimal | str,
    period: str = "monthly",
    start_date: date,
) -> BudgetResponse:
    """Create the budget for a category and period, or give the one that
    exists its new amount. ``category_id`` None is the overall budget.

    A deleted budget still holds its row ((user, category, period) is
    unique), so it comes back to life, starting on ``start_date``. Raises
    ValueError (pydantic's) for an amount that isn't above zero or doesn't
    fit the column.
    """
    checked = BudgetUpdate.model_validate({"amount": amount}).amount
    assert checked is not None
    budget = current_budget(await category_budgets(session, user_id, category_id), period)
    if budget is None:
        budget = Budget(
            user_id=user_id, category_id=category_id, period=period, start_date=start_date
        )
        session.add(budget)
    elif not budget.is_active:
        budget.start_date = start_date
    budget.amount = float(checked)
    budget.is_active = True
    await session.flush()
    await session.refresh(budget)
    await session.refresh(budget, ["category"])
    return BudgetResponse.model_validate(budget)
