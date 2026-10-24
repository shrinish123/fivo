from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundError
from app.models.budget import Budget
from app.models.transaction import Transaction
from app.schemas.budget import (
    BudgetCreate,
    BudgetOverviewResponse,
    BudgetResponse,
    BudgetUpdate,
    BudgetWithActualResponse,
)
from app.schemas.category import CategoryResponse

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.voice_call import VoiceCall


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
    actual = await _compute_actual_spending(
        session, user_id, budget.category_id, budget.start_date, budget.end_date
    )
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

    for budget in budgets:
        actual = await _compute_actual_spending(
            session, user_id, budget.category_id, budget.start_date, budget.end_date
        )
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


async def _compute_actual_spending(
    session: AsyncSession,
    user_id: uuid.UUID,
    category_id: uuid.UUID | None,
    start_date: date,
    end_date: date | None,
) -> Decimal:
    """Expense total for one budget's window.

    ``category_id=None`` is the user's overall (cross-category) budget,
    created during onboarding — it sums ALL expenses, matching
    ``analytics_service.budget_vs_actual``. Passing None through as a
    filter instead would compile to ``category_id IS NULL`` and quietly
    count only uncategorized spend.
    """
    query = select(func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.user_id == user_id,
        Transaction.transaction_type == "expense",
        func.date(Transaction.occurred_at) >= start_date,
    )
    if category_id is not None:
        query = query.where(Transaction.category_id == category_id)
    if end_date:
        query = query.where(func.date(Transaction.occurred_at) <= end_date)

    result = await session.execute(query)
    return Decimal(str(result.scalar() or 0))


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


async def set_from_call(
    session: AsyncSession,
    call: VoiceCall,
    user: User,
    category: str | None,
    amount: float,
) -> dict[str, Any]:
    """set_budget on a call: create or change a monthly cap, once the user
    said yes to the readback. Only when users.call_budget_edits is on."""
    from app.services.review_service import spoken_category
    from app.services.voice_call_service import CallToolError, _money, local_now

    if not user.call_budget_edits:
        raise CallToolError(
            "Changing budgets on calls is off. They can turn it on in Settings, Fivo calls."
        )
    if amount <= 0:
        raise CallToolError("The budget needs an amount above zero")
    found = await spoken_category(session, user, category)
    # Inactive rows count too: (user, category, period) is unique.
    budget = (
        await session.execute(
            select(Budget).where(
                Budget.user_id == user.id,
                Budget.category_id == found.id if found else Budget.category_id.is_(None),
                Budget.period == "monthly",
            )
        )
    ).scalar_one_or_none()
    previous = Decimal(str(budget.amount)) if budget and budget.is_active else None
    if budget is None:
        budget = Budget(
            user_id=user.id,
            category_id=found.id if found else None,
            period="monthly",
            start_date=local_now(user).date().replace(day=1),
        )
        session.add(budget)
    budget.amount = amount
    budget.is_active = True
    await session.flush()
    name = f"{found.name} budget" if found else "Overall budget"
    if previous is None:
        summary = f"{name} set to {_money(amount)} a month."
    else:
        summary = f"{name} changed from {_money(previous)} to {_money(amount)} a month."
    return {
        "budget": name,
        "amount": amount,
        "previous": float(previous) if previous else None,
        "summary": summary,
    }
