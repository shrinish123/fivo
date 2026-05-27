import calendar
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.budget import Budget
from app.models.category import Category
from app.models.transaction import Transaction
from app.schemas.analytics import (
    BudgetVsActualItem,
    BudgetVsActualResponse,
    CategoryBreakdownItem,
    CategoryBreakdownResponse,
    MonthlySummaryResponse,
    TrendPoint,
    TrendResponse,
)

_COMPLETED = ("completed",)


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    _, last_day = calendar.monthrange(year, month)
    end = date(year, month, last_day)
    return start, end


def _parse_month(month: str) -> tuple[int, int]:
    parts = month.split("-")
    if len(parts) != 2:
        raise ValueError(f"Invalid month '{month}', expected YYYY-MM")
    return int(parts[0]), int(parts[1])


async def monthly_summary(
    session: AsyncSession, user_id: uuid.UUID, *, month: str
) -> MonthlySummaryResponse:
    year, m = _parse_month(month)
    start, end = _month_bounds(year, m)

    stmt = (
        select(
            Transaction.transaction_type,
            func.coalesce(func.sum(Transaction.amount), 0).label("amount"),
            func.count(Transaction.id).label("cnt"),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.status.in_(_COMPLETED),
            func.date(Transaction.occurred_at) >= start,
            func.date(Transaction.occurred_at) <= end,
        )
        .group_by(Transaction.transaction_type)
    )

    result = await session.execute(stmt)
    income = expense = 0.0
    count = 0
    for row in result.all():
        t = row.transaction_type
        amt = float(row.amount or 0)
        count += int(row.cnt or 0)
        if t == "income":
            income += amt
        elif t == "expense":
            expense += amt

    return MonthlySummaryResponse(
        month=f"{year:04d}-{m:02d}",
        income=income,
        expense=expense,
        net=income - expense,
        transaction_count=count,
    )


async def category_breakdown(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    date_from: date,
    date_to: date,
    transaction_type: str = "expense",
    limit: int = 10,
) -> CategoryBreakdownResponse:
    # Aggregate amount per category in the window
    stmt = (
        select(
            Transaction.category_id,
            Category.name.label("category_name"),
            func.coalesce(func.sum(Transaction.amount), 0).label("amount"),
        )
        .outerjoin(Category, Transaction.category_id == Category.id)
        .where(
            Transaction.user_id == user_id,
            Transaction.transaction_type == transaction_type,
            Transaction.status.in_(_COMPLETED),
            func.date(Transaction.occurred_at) >= date_from,
            func.date(Transaction.occurred_at) <= date_to,
        )
        .group_by(Transaction.category_id, Category.name)
        .order_by(func.sum(Transaction.amount).desc())
    )

    rows = (await session.execute(stmt)).all()
    total = sum(float(r.amount or 0) for r in rows)

    items: list[CategoryBreakdownItem] = []
    for r in rows[:limit]:
        amount = float(r.amount or 0)
        pct = (amount / total * 100.0) if total > 0 else 0.0
        items.append(
            CategoryBreakdownItem(
                category_id=r.category_id,
                category_name=r.category_name or "Uncategorized",
                amount=amount,
                percentage=pct,
            )
        )

    # Roll the tail into a single "Other" bucket
    if len(rows) > limit:
        other_amount = sum(float(r.amount or 0) for r in rows[limit:])
        items.append(
            CategoryBreakdownItem(
                category_id=None,
                category_name="Other",
                amount=other_amount,
                percentage=(other_amount / total * 100.0) if total > 0 else 0.0,
            )
        )

    return CategoryBreakdownResponse(
        date_from=date_from.isoformat(),
        date_to=date_to.isoformat(),
        transaction_type=transaction_type,
        total=total,
        items=items,
    )


async def spending_trend(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    months: int = 6,
    ending: date | None = None,
) -> TrendResponse:
    if months < 1 or months > 24:
        raise ValueError("months must be between 1 and 24")

    end = ending or date.today()
    # First day of the earliest month in the window
    year = end.year
    month = end.month - (months - 1)
    while month <= 0:
        month += 12
        year -= 1
    start = date(year, month, 1)

    bucket = func.date_trunc("month", Transaction.occurred_at).label("bucket")
    stmt = (
        select(
            bucket,
            Transaction.transaction_type,
            func.coalesce(func.sum(Transaction.amount), 0).label("amount"),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.status.in_(_COMPLETED),
            func.date(Transaction.occurred_at) >= start,
            func.date(Transaction.occurred_at)
            <= date(end.year, end.month, calendar.monthrange(end.year, end.month)[1]),
        )
        .group_by(bucket, Transaction.transaction_type)
        .order_by(bucket)
    )

    rows = (await session.execute(stmt)).all()

    # Initialize all buckets with zeros so missing months render correctly
    series: dict[str, dict[str, float]] = {}
    y, m = start.year, start.month
    for _ in range(months):
        key = f"{y:04d}-{m:02d}"
        series[key] = {"income": 0.0, "expense": 0.0}
        m += 1
        if m > 12:
            m = 1
            y += 1

    for r in rows:
        bucket_dt: datetime = r.bucket
        key = f"{bucket_dt.year:04d}-{bucket_dt.month:02d}"
        if key not in series:
            continue
        if r.transaction_type == "income":
            series[key]["income"] += float(r.amount or 0)
        elif r.transaction_type == "expense":
            series[key]["expense"] += float(r.amount or 0)

    points = [
        TrendPoint(
            month=k,
            income=v["income"],
            expense=v["expense"],
            net=v["income"] - v["expense"],
        )
        for k, v in series.items()
    ]
    return TrendResponse(months=points)


async def budget_vs_actual(
    session: AsyncSession, user_id: uuid.UUID, *, month: str
) -> BudgetVsActualResponse:
    year, m = _parse_month(month)
    start, end = _month_bounds(year, m)

    # Pull active budgets whose period overlaps this month
    bud_stmt = (
        select(Budget, Category.name)
        .join(Category, Category.id == Budget.category_id)
        .where(
            Budget.user_id == user_id,
            Budget.is_active.is_(True),
            Budget.start_date <= end,
            (Budget.end_date.is_(None)) | (Budget.end_date >= start),
        )
    )
    budgets = (await session.execute(bud_stmt)).all()

    if not budgets:
        return BudgetVsActualResponse(month=f"{year:04d}-{m:02d}", items=[])

    # Aggregate actual expense per category for the month
    cat_ids = [b.Budget.category_id for b in budgets]
    actual_stmt = (
        select(
            Transaction.category_id,
            func.coalesce(func.sum(Transaction.amount), 0).label("amount"),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.transaction_type == "expense",
            Transaction.status.in_(_COMPLETED),
            Transaction.category_id.in_(cat_ids),
            func.date(Transaction.occurred_at) >= start,
            func.date(Transaction.occurred_at) <= end,
        )
        .group_by(Transaction.category_id)
    )
    actuals = {
        r.category_id: float(r.amount or 0)
        for r in (await session.execute(actual_stmt)).all()
    }

    items: list[BudgetVsActualItem] = []
    for row in budgets:
        b: Budget = row.Budget
        name: str = row.name
        # Normalize budgeted amount to monthly for non-monthly periods
        budgeted = float(b.amount)
        if b.period == "quarterly":
            budgeted = budgeted / 3.0
        elif b.period == "yearly":
            budgeted = budgeted / 12.0
        actual = actuals.get(b.category_id, 0.0)
        items.append(
            BudgetVsActualItem(
                budget_id=b.id,
                category_id=b.category_id,
                category_name=name,
                budgeted=budgeted,
                actual=actual,
                remaining=budgeted - actual,
                utilization_pct=(actual / budgeted * 100.0) if budgeted > 0 else 0.0,
            )
        )

    items.sort(key=lambda it: it.utilization_pct, reverse=True)
    return BudgetVsActualResponse(month=f"{year:04d}-{m:02d}", items=items)


# Future hook (currently unused). Avoids importing timedelta only here.
__all__ = (
    "monthly_summary",
    "category_breakdown",
    "spending_trend",
    "budget_vs_actual",
    "timedelta",
)
