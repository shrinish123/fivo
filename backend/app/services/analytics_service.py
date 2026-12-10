import calendar
import uuid
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import exists, func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Subquery

from app.core import local_time
from app.models.account import Account
from app.models.budget import Budget
from app.models.category import Category
from app.models.transaction import Transaction
from app.models.transaction_allocation import TransactionAllocation
from app.models.user import User
from app.schemas.analytics import (
    BudgetContributionItem,
    BudgetContributionsResponse,
    BudgetVsActualItem,
    BudgetVsActualResponse,
    CategoryBreakdownItem,
    CategoryBreakdownResponse,
    DailySpendResponse,
    MonthlySummaryResponse,
    TrendPoint,
    TrendResponse,
)
from app.services import streak_service

_COMPLETED = ("completed",)
# The label of the row that sums the categories past a breakdown's limit.
REST_NAME = "Everything else"


def effective_amounts(user_id: uuid.UUID, tz: ZoneInfo) -> Subquery:
    """Subquery yielding one row per "effective" budget event for analytics.

    For a transaction WITHOUT allocations, emits a single row using its
    occurred_at (truncated to month). For a transaction WITH allocations,
    emits one row per allocation using the allocation's period_start.
    Days and months are the user's own (``tz``), not UTC's.

    Columns: transaction_id, transaction_type, category_id, status,
             month_start (DATE, first of month), effective_date (DATE: the
             day it counts on, occurred_at's date or the chunk's
             period_start), amount.
    """
    has_alloc = exists().where(TransactionAllocation.transaction_id == Transaction.id)

    non_distributed = select(
        Transaction.id.label("transaction_id"),
        Transaction.user_id.label("user_id"),
        Transaction.transaction_type.label("transaction_type"),
        Transaction.category_id.label("category_id"),
        Transaction.status.label("status"),
        local_time.local_month(Transaction.occurred_at, tz).label("month_start"),
        local_time.local_date(Transaction.occurred_at, tz).label("effective_date"),
        Transaction.amount.label("amount"),
    ).where(Transaction.user_id == user_id, ~has_alloc)

    distributed = (
        select(
            Transaction.id.label("transaction_id"),
            Transaction.user_id.label("user_id"),
            Transaction.transaction_type.label("transaction_type"),
            Transaction.category_id.label("category_id"),
            Transaction.status.label("status"),
            TransactionAllocation.period_start.label("month_start"),
            TransactionAllocation.period_start.label("effective_date"),
            TransactionAllocation.amount.label("amount"),
        )
        .select_from(
            TransactionAllocation.__table__.join(
                Transaction.__table__,
                Transaction.id == TransactionAllocation.transaction_id,
            )
        )
        .where(Transaction.user_id == user_id)
    )

    return union_all(non_distributed, distributed).subquery("effective_amounts")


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


async def daily_spend(session: AsyncSession, user: User, *, month: str) -> DailySpendResponse:
    """Spending per day for ``month`` and the month before, which days
    have something logged, the overall monthly budget and the currency.
    Six queries."""
    year, m = _parse_month(month)
    first, last = _month_bounds(year, m)
    prev_first, prev_last = _month_bounds(
        *_parse_month((first - timedelta(days=1)).strftime("%Y-%m"))
    )
    tz = local_time.user_tz(user)

    eff = effective_amounts(user.id, tz)
    rows = await session.execute(
        select(eff.c.effective_date, func.sum(eff.c.amount))
        .where(
            eff.c.transaction_type == "expense",
            eff.c.status == "completed",
            eff.c.effective_date >= prev_first,
            eff.c.effective_date <= last,
        )
        .group_by(eff.c.effective_date)
    )
    by_day = {day: float(amount or 0) for day, amount in rows.all()}

    def series(start: date, end: date) -> list[float]:
        return [by_day.get(start + timedelta(days=i), 0.0) for i in range((end - start).days + 1)]

    logged = await streak_service.logged_days(session, user, first)
    # The overall monthly budget covering this month; failing that, one
    # that starts later (set up ahead, so the card can say when).
    overall = (
        await session.execute(
            select(Budget.amount, Budget.start_date)
            .where(
                Budget.user_id == user.id,
                Budget.category_id.is_(None),
                Budget.period == "monthly",
                Budget.is_active.is_(True),
                (Budget.end_date.is_(None)) | (Budget.end_date >= first),
            )
            .order_by(Budget.start_date.desc())
        )
    ).all()
    current = next((row for row in overall if row.start_date <= last), None)
    upcoming = min((row.start_date for row in overall if row.start_date > last), default=None)
    currency = await session.scalar(
        select(Account.currency)
        .where(Account.user_id == user.id, Account.is_active.is_(True))
        .order_by(Account.is_primary.desc(), Account.created_at)
        .limit(1)
    )
    today = local_time.today_in(tz)
    return DailySpendResponse(
        month=f"{year:04d}-{m:02d}",
        today=today if first <= today <= last else None,
        spend=series(first, last),
        previous_month=prev_first.strftime("%Y-%m"),
        previous_spend=series(prev_first, prev_last),
        logged=[first + timedelta(days=i) in logged for i in range((last - first).days + 1)],
        budget=float(current.amount) if current is not None else None,
        budget_starts_on=upcoming if current is None else None,
        currency=currency or user.preferred_currency,
    )


async def monthly_summary(
    session: AsyncSession, user_id: uuid.UUID, *, month: str
) -> MonthlySummaryResponse:
    year, m = _parse_month(month)
    start, _end = _month_bounds(year, m)

    # Effective amounts honor distribution: each allocation contributes to its
    # own month_start; non-distributed txns contribute via occurred_at.
    eff = effective_amounts(user_id, await local_time.tz_of(session, user_id))
    stmt = (
        select(
            eff.c.transaction_type,
            func.coalesce(func.sum(eff.c.amount), 0).label("amount"),
            func.count(eff.c.transaction_id.distinct()).label("cnt"),
        )
        .where(
            eff.c.status.in_(_COMPLETED),
            eff.c.month_start == start,
        )
        .group_by(eff.c.transaction_type)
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
    # Aggregate per-category over the window using effective amounts, by
    # the day each one counts on. A plain transaction counts on the day it
    # happened, so a week (24-30 Nov) is a real week. A distributed
    # transaction's chunks count on their period_start (the 1st of their
    # month), so a vacation distributed May-Jul shows its July chunk in any
    # window that includes 1 July.
    eff = effective_amounts(user_id, await local_time.tz_of(session, user_id))
    stmt = (
        select(
            eff.c.category_id,
            Category.name.label("category_name"),
            func.coalesce(func.sum(eff.c.amount), 0).label("amount"),
        )
        .outerjoin(Category, eff.c.category_id == Category.id)
        .where(
            eff.c.transaction_type == transaction_type,
            eff.c.status.in_(_COMPLETED),
            eff.c.effective_date >= date_from,
            eff.c.effective_date <= date_to,
        )
        .group_by(eff.c.category_id, Category.name)
        # Biggest first; ties in a fixed order so two reads agree.
        .order_by(func.sum(eff.c.amount).desc(), Category.name)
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

    # The categories past the limit, summed into one last row. Named so it
    # can't be taken for a category: "Other" is a real default category.
    if len(rows) > limit:
        rest_amount = sum(float(r.amount or 0) for r in rows[limit:])
        items.append(
            CategoryBreakdownItem(
                category_id=None,
                category_name=REST_NAME,
                amount=rest_amount,
                percentage=(rest_amount / total * 100.0) if total > 0 else 0.0,
                is_rest=True,
                categories=len(rows) - limit,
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

    tz = await local_time.tz_of(session, user_id)
    end = ending or local_time.today_in(tz)
    # First day of the earliest month in the window
    year = end.year
    month = end.month - (months - 1)
    while month <= 0:
        month += 12
        year -= 1
    start = date(year, month, 1)

    # Spending trend uses effective amounts so a distributed vacation
    # shows as smooth peaks across its months rather than one giant spike.
    eff = effective_amounts(user_id, tz)
    end_of_window = date(end.year, end.month, calendar.monthrange(end.year, end.month)[1])
    stmt = (
        select(
            eff.c.month_start.label("bucket"),
            eff.c.transaction_type,
            func.coalesce(func.sum(eff.c.amount), 0).label("amount"),
        )
        .where(
            eff.c.status.in_(_COMPLETED),
            eff.c.month_start >= start,
            eff.c.month_start <= end_of_window,
        )
        .group_by(eff.c.month_start, eff.c.transaction_type)
        .order_by(eff.c.month_start)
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
        bucket_dt: date = r.bucket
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

    # Pull active budgets whose period overlaps this month.
    # OUTER join with Category so the overall budget (category_id NULL,
    # created during onboarding) is included — an INNER join would silently
    # drop it.
    bud_stmt = (
        select(Budget, Category.name)
        .outerjoin(Category, Category.id == Budget.category_id)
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

    # Effective-amounts-aware aggregation: distributed txns contribute their
    # allocation for THIS month, not their full source amount.
    eff = effective_amounts(user_id, await local_time.tz_of(session, user_id))

    # Aggregate per-category actuals (skip the overall budget — handled below)
    cat_ids = [b.Budget.category_id for b in budgets if b.Budget.category_id is not None]
    actuals: dict[uuid.UUID, float] = {}
    if cat_ids:
        per_cat_stmt = (
            select(
                eff.c.category_id,
                func.coalesce(func.sum(eff.c.amount), 0).label("amount"),
            )
            .where(
                eff.c.transaction_type == "expense",
                eff.c.status.in_(_COMPLETED),
                eff.c.category_id.in_(cat_ids),
                eff.c.month_start == start,
            )
            .group_by(eff.c.category_id)
        )
        actuals = {
            r.category_id: float(r.amount or 0)
            for r in (await session.execute(per_cat_stmt)).all()
        }

    # Overall budget: sum ALL expenses for the month (regardless of category).
    overall_actual: float = 0.0
    if any(b.Budget.category_id is None for b in budgets):
        total_stmt = select(func.coalesce(func.sum(eff.c.amount), 0)).where(
            eff.c.transaction_type == "expense",
            eff.c.status.in_(_COMPLETED),
            eff.c.month_start == start,
        )
        overall_actual = float((await session.execute(total_stmt)).scalar() or 0)

    items: list[BudgetVsActualItem] = []
    for row in budgets:
        b: Budget = row.Budget
        cat_name: str | None = row.name
        # Normalize budgeted amount to monthly for non-monthly periods
        budgeted = float(b.amount)
        if b.period == "quarterly":
            budgeted = budgeted / 3.0
        elif b.period == "yearly":
            budgeted = budgeted / 12.0
        if b.category_id is None:
            actual = overall_actual
            display_name = "Overall"
        else:
            actual = actuals.get(b.category_id, 0.0)
            display_name = cat_name or "Uncategorized"
        items.append(
            BudgetVsActualItem(
                budget_id=b.id,
                category_id=b.category_id,
                category_name=display_name,
                budgeted=budgeted,
                actual=actual,
                remaining=budgeted - actual,
                utilization_pct=(actual / budgeted * 100.0) if budgeted > 0 else 0.0,
            )
        )

    items.sort(key=lambda it: it.utilization_pct, reverse=True)
    return BudgetVsActualResponse(month=f"{year:04d}-{m:02d}", items=items)


async def budget_contributions(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    month: str,
    category_id: uuid.UUID | None,
) -> BudgetContributionsResponse:
    """List every txn slice that contributes to the requested budget bar.

    For a non-distributed txn the slice == its full amount. For a distributed
    txn we return one row per source txn with the allocation amount for the
    requested month + distribution metadata so the UI can show "X of Y across
    N months."

    `category_id=None` returns contributions for the "Overall" budget — all
    expenses for the month regardless of category.
    """
    year, m = _parse_month(month)
    start, end = _month_bounds(year, m)
    tz = await local_time.tz_of(session, user_id)

    # Resolve category name (just for the response payload — purely display)
    category_name = "Overall"
    if category_id is not None:
        cat = (
            await session.execute(select(Category.name).where(Category.id == category_id))
        ).scalar_one_or_none()
        category_name = cat or "Uncategorized"

    # -- Non-distributed txns: full amount in occurred_at's month --
    has_alloc = exists().where(TransactionAllocation.transaction_id == Transaction.id)
    non_dist_stmt = (
        select(
            Transaction.id,
            Transaction.merchant_name,
            Transaction.occurred_at,
            Transaction.amount,
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.transaction_type == "expense",
            Transaction.status.in_(_COMPLETED),
            *local_time.within_days(Transaction.occurred_at, tz, start, end),
            ~has_alloc,
        )
        .order_by(Transaction.occurred_at.desc())
    )
    if category_id is not None:
        non_dist_stmt = non_dist_stmt.where(Transaction.category_id == category_id)

    non_dist_rows = (await session.execute(non_dist_stmt)).all()

    # -- Distributed txns: one row per allocation that lands in this month --
    dist_stmt = (
        select(
            Transaction.id,
            Transaction.merchant_name,
            Transaction.occurred_at,
            Transaction.amount.label("source_amount"),
            TransactionAllocation.amount.label("slice"),
            func.count(TransactionAllocation.id).over(partition_by=Transaction.id).label("months"),
            func.min(TransactionAllocation.period_start)
            .over(partition_by=Transaction.id)
            .label("dist_start"),
            func.max(TransactionAllocation.period_start)
            .over(partition_by=Transaction.id)
            .label("dist_end"),
        )
        .select_from(
            TransactionAllocation.__table__.join(
                Transaction.__table__,
                Transaction.id == TransactionAllocation.transaction_id,
            )
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.transaction_type == "expense",
            Transaction.status.in_(_COMPLETED),
            TransactionAllocation.period_start == start,
        )
    )
    if category_id is not None:
        dist_stmt = dist_stmt.where(Transaction.category_id == category_id)

    dist_rows = (await session.execute(dist_stmt)).all()

    items: list[BudgetContributionItem] = []
    for r in non_dist_rows:
        items.append(
            BudgetContributionItem(
                transaction_id=r.id,
                merchant_name=r.merchant_name,
                occurred_at=r.occurred_at,
                contribution=float(r.amount),
                source_amount=float(r.amount),
                is_distributed=False,
            )
        )
    # Distinct loop variable: these rows have a wider shape than
    # non_dist_rows, so reusing `r` gave the name two incompatible types.
    for dr in dist_rows:
        items.append(
            BudgetContributionItem(
                transaction_id=dr.id,
                merchant_name=dr.merchant_name,
                occurred_at=dr.occurred_at,
                contribution=float(dr.slice),
                source_amount=float(dr.source_amount),
                is_distributed=True,
                distribution_months=int(dr.months),
                distribution_start_month=dr.dist_start,
                distribution_end_month=dr.dist_end,
            )
        )

    # Sort by contribution descending (biggest hitters first) — easy
    # scanning for "what's eating my budget".
    items.sort(key=lambda x: x.contribution, reverse=True)
    total = sum(x.contribution for x in items)

    return BudgetContributionsResponse(
        month=f"{year:04d}-{m:02d}",
        category_id=category_id,
        category_name=category_name,
        total=total,
        items=items,
    )


# Future hook (currently unused). Avoids importing timedelta only here.
__all__ = (
    "monthly_summary",
    "category_breakdown",
    "spending_trend",
    "budget_vs_actual",
    "timedelta",
)
