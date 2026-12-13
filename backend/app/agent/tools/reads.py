"""Read-only agent tools.

Each tool returns a JSON-serialisable dict the planner sees verbatim in
the next round, plus a ``summary`` field the UI uses as the tool-card
title (e.g. "Found 12 transactions in Apr 2026"). Handlers are thin
wrappers over existing services — no business logic here.
"""

from __future__ import annotations

import calendar
import uuid
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.tools import dated
from app.agent.tools.resolvers import resolve_category
from app.core import local_time
from app.models.transaction import Transaction
from app.services import (
    account_service,
    analytics_service,
    budget_service,
    category_service,
    insight_service,
    recurring_service,
    transaction_service,
)

_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


# ---------------------------------------------------------------------------
# 1. list_transactions
# ---------------------------------------------------------------------------


class ListTransactionsArgs(dated.InPeriod):
    merchant: str | None = Field(
        default=None, description="Case-insensitive substring of merchant name."
    )
    category: str | None = Field(default=None, description="Category name (case-insensitive).")
    min_amount: float | None = Field(default=None, ge=0)
    max_amount: float | None = Field(default=None, ge=0)
    limit: int = Field(default=20, ge=1, le=50)


async def list_transactions(
    args: ListTransactionsArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    # `category` is a NAME hint. Resolve it to an id and push the filter
    # into SQL — filtering post-hoc over one page silently under-reports
    # ("3 food transactions" when the page's 20 rows only held 3 of them).
    category_id: uuid.UUID | None = None
    if args.category:
        category = await resolve_category(session, user_id, args.category)
        if category is None:
            return {
                "ok": False,
                "error": (
                    f"No category matches '{args.category}'. Call "
                    "list_categories to see the valid names, then retry."
                ),
            }
        category_id = category.id

    response = await transaction_service.list_transactions(
        session,
        user_id,
        page=1,
        per_page=args.limit,
        category_id=category_id,
        date_from=args.start_date,
        date_to=args.end_date,
        merchant=args.merchant,
        amount_min=args.min_amount,
        amount_max=args.max_amount,
    )

    items: list[dict[str, Any]] = []
    for group in response.groups:
        for txn in group.transactions:
            items.append(
                {
                    "id": str(txn.id),
                    "occurred_at": txn.occurred_at.isoformat(),
                    "merchant": txn.merchant_name,
                    "amount": float(txn.amount),
                    "type": txn.transaction_type,
                    "category": txn.category.name if txn.category else None,
                }
            )

    summary = f"Found {len(items)} transaction{'s' if len(items) != 1 else ''}" + (
        f" between {args.start_date} and {args.end_date}"
        if args.start_date and args.end_date
        else ""
    )
    return {"summary": summary, "items": items, "count": len(items)}


# ---------------------------------------------------------------------------
# 2. get_transaction
# ---------------------------------------------------------------------------


class GetTransactionArgs(BaseModel):
    transaction_id: uuid.UUID


async def get_transaction(
    args: GetTransactionArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    txn = await transaction_service.get_transaction(session, user_id, args.transaction_id)
    return {
        "summary": f"Loaded transaction {txn.merchant_name} for {float(txn.amount):.2f}",
        "transaction": {
            "id": str(txn.id),
            "merchant": txn.merchant_name,
            "amount": float(txn.amount),
            "type": txn.transaction_type,
            "category": txn.category.name if txn.category else None,
            "occurred_at": txn.occurred_at.isoformat(),
            "description": txn.description,
            # TransactionDistributionResponse carries the schedule, not a
            # per-month scalar — the last slice absorbs the rounding
            # remainder, so there isn't one true "per month". Report the
            # window plus the first slice, which is what the user hears
            # as "about X a month".
            "distribution": (
                {
                    "months": txn.distribution.months,
                    "start_month": txn.distribution.start_month.isoformat(),
                    "end_month": txn.distribution.end_month.isoformat(),
                    "per_month": (
                        float(txn.distribution.allocations[0].amount)
                        if txn.distribution.allocations
                        else None
                    ),
                }
                if txn.distribution
                else None
            ),
        },
    }


# ---------------------------------------------------------------------------
# 3. list_recurring
# ---------------------------------------------------------------------------


class ListRecurringArgs(BaseModel):
    status: str | None = Field(
        default=None,
        description="'active' or 'paused' to filter. Omit for all rules.",
    )
    include_usage: bool = Field(
        default=False,
        description=(
            "When true, each item also includes days_since_last_run and a "
            "suggest_action hint ('keep'/'review'/'cancel') based on "
            "whether the rule has fired recently. Use this for "
            "'find subscriptions I should cancel' style asks."
        ),
    )


async def list_recurring(
    args: ListRecurringArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    rules = await recurring_service.list_recurring(session, user_id)
    today = await local_time.today_of(session, user_id)

    items: list[dict[str, Any]] = []
    for r in rules:
        if args.status == "active" and not r.is_active:
            continue
        if args.status == "paused" and r.is_active:
            continue
        entry: dict[str, Any] = {
            "id": str(r.id),
            "merchant": r.merchant_name,
            "amount": float(r.amount),
            "type": r.transaction_type,
            "category": r.category.name if r.category else None,
            "frequency": r.frequency,
            "interval": r.interval,
            "next_run_date": (r.next_run_date.isoformat() if r.next_run_date else None),
            "is_active": r.is_active,
        }
        if args.include_usage:
            last = r.last_run_date
            days = (today - last).days if last else None
            entry["last_run_date"] = last.isoformat() if last else None
            entry["days_since_last_run"] = days
            # Suggest_action thresholds: never fired and >30d old → cancel;
            # fired but >60d quiet on a monthly+ rule → review; otherwise keep.
            if last is None and days is None:
                entry["suggest_action"] = "review"
            elif days is not None and days > 60:
                entry["suggest_action"] = "cancel"
            elif days is not None and days > 30:
                entry["suggest_action"] = "review"
            else:
                entry["suggest_action"] = "keep"
        items.append(entry)
    summary = f"Found {len(items)} recurring rule{'s' if len(items) != 1 else ''}"
    return {"summary": summary, "items": items, "count": len(items)}


# ---------------------------------------------------------------------------
# 4. list_budgets
# ---------------------------------------------------------------------------


class ListBudgetsArgs(BaseModel):
    month: dated.LookupMonth = Field(
        default=None,
        pattern=_MONTH_PATTERN,
        json_schema_extra=dated.described(
            "A month. Omit for the live current-period overview; pass one to see "
            "how budgets landed in it."
        ),
        description=(
            "A month, in the user's words. Omit for the live current-period overview. "
            "Pass a month to see how budgets landed in that specific month "
            "(including past months)."
        ),
    )


async def list_budgets(
    args: ListBudgetsArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    if args.month is not None:
        return await _budgets_for_month(session, user_id, args.month)

    overview = await budget_service.get_budget_overview(session, user_id)
    items = [
        {
            "id": str(b.id),
            "category": b.category.name if b.category else None,
            "allocated": float(b.allocated),
            "actual": float(b.actual),
            "remaining": float(b.remaining),
            "percentage_used": float(b.percentage_used),
            "status": b.status,
            "period": b.period,
        }
        for b in overview.budgets
    ]
    summary = (
        f"Tracking {len(items)} budget{'s' if len(items) != 1 else ''}: "
        f"{float(overview.total_spent):.2f} of "
        f"{float(overview.total_allocated):.2f} spent "
        f"({float(overview.overall_percentage):.1f}%)"
    )
    return {
        "summary": summary,
        "items": items,
        "total_allocated": float(overview.total_allocated),
        "total_spent": float(overview.total_spent),
        "overall_percentage": float(overview.overall_percentage),
    }


async def _budgets_for_month(
    session: AsyncSession, user_id: uuid.UUID, month: str
) -> dict[str, Any]:
    """Month-pinned variant, normalized to the same item shape as the live
    overview so the planner reads one field set regardless of which branch
    ran."""
    response = await analytics_service.budget_vs_actual(session, user_id, month=month)
    items: list[dict[str, Any]] = []
    total_allocated = 0.0
    total_spent = 0.0
    for b in response.items:
        items.append(
            {
                "id": str(b.budget_id),
                "category": b.category_name,
                "allocated": b.budgeted,
                "actual": b.actual,
                "remaining": b.remaining,
                "percentage_used": b.utilization_pct,
                "status": _budget_status(b.utilization_pct),
                "period": month,
            }
        )
        total_allocated += b.budgeted
        total_spent += b.actual
    overall = (total_spent / total_allocated * 100) if total_allocated else 0.0
    summary = (
        f"{len(items)} budget{'s' if len(items) != 1 else ''} in {month}: "
        f"{total_spent:.2f} of {total_allocated:.2f} spent "
        f"({overall:.1f}%)"
    )
    return {
        "summary": summary,
        "items": items,
        "month": month,
        "total_allocated": round(total_allocated, 2),
        "total_spent": round(total_spent, 2),
        "overall_percentage": round(overall, 1),
    }


def _is_month_so_far(start: date, end: date, today: date) -> bool:
    """The month the user is in, from its 1st up to today: asked for as
    "1st to today" or as the whole month, which has no later days yet."""
    this_month = (today.year, today.month)
    return (
        start.day == 1
        and (start.year, start.month) == this_month
        and (end.year, end.month) == this_month
        and end >= today
    )


def _previous_window(start: date, end: date, today: date) -> tuple[date, date]:
    """The window to compare [start, end] against.

    The month so far (1-8 Dec, asked on the 8th) compares with the same
    days of the month before (1-8 Nov): "am I spending more than last
    month?" is not a question about the last week of November, and eight
    days against a whole month would always look like a drop. Whole
    calendar months in the past compare with the same number of whole
    months before them, so "June vs May" is 1-31 May, not the 30 days
    before June. Any other window compares with the same number of days
    just before it, so 24-30 Nov compares with 17-23 Nov.
    """
    if _is_month_so_far(start, end, today):
        prev_start = _shift_months(start, -1)
        last_day = calendar.monthrange(prev_start.year, prev_start.month)[1]
        return prev_start, prev_start.replace(day=min(today.day, last_day))
    if start.day == 1 and (end + timedelta(days=1)).day == 1:
        span = (end.year - start.year) * 12 + (end.month - start.month) + 1
        prev_start = _shift_months(start, -span)
        return prev_start, start - timedelta(days=1)
    length = end - start
    prev_end = start - timedelta(days=1)
    return prev_end - length, prev_end


def _shift_months(anchor: date, delta: int) -> date:
    """Move a first-of-month date by ``delta`` months (negative = back)."""
    total = anchor.year * 12 + (anchor.month - 1) + delta
    return date(total // 12, total % 12 + 1, 1)


def _budget_status(pct: float) -> str:
    """Same thresholds budget_service uses, so the two branches of
    list_budgets never disagree on what 'warning' means."""
    if pct >= 100:
        return "exceeded"
    if pct >= 80:
        return "warning"
    return "on_track"


# ---------------------------------------------------------------------------
# 5. list_accounts
# ---------------------------------------------------------------------------


class ListAccountsArgs(BaseModel):
    """No filters — list all active accounts with their balances."""


async def list_accounts(
    _args: ListAccountsArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    accounts = await account_service.list_accounts(session, user_id)
    items: list[dict[str, Any]] = [
        {
            "id": str(a.id),
            "name": a.name,
            "type": a.account_type,
            "balance": float(a.balance),
            "currency": a.currency,
            "is_primary": a.is_primary,
        }
        for a in accounts
    ]
    total = sum(float(item["balance"]) for item in items)
    summary = f"{len(items)} account{'s' if len(items) != 1 else ''}, total balance {total:.2f}"
    return {
        "summary": summary,
        "items": items,
        "total_balance": total,
        "count": len(items),
    }


# ---------------------------------------------------------------------------
# 6. category_breakdown
# ---------------------------------------------------------------------------


class CategoryBreakdownArgs(dated.InPeriod):
    transaction_type: str = Field(
        default="expense",
        description="'expense' (default) or 'income'.",
    )
    limit: int = Field(default=10, ge=1, le=25)
    compare_to_previous: bool = Field(
        default=False,
        description=(
            "When true, also runs the window to compare with and attaches "
            "previous_amount / delta / delta_pct per category plus "
            "previous_total. For 'vs last month', pass this month as the "
            "period: it compares with the same days of last month and "
            "adds last month's full total as previous_month_total. A whole "
            "past month compares with the month before it; any other range "
            "(e.g. a week) with the same number of days just before it. Use "
            "this for 'vs last week', 'vs last month' or 'am I spending "
            "more' instead of calling this tool twice."
        ),
    )


async def category_breakdown(
    args: CategoryBreakdownArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    today_ = await local_time.today_of(session, user_id)
    if args.start_date is None and args.end_date is None:
        start, end = today_.replace(day=1), today_  # no period said: this month so far
    else:
        # "till last month": from the first record on.
        start, end = args.start_date or date(2000, 1, 1), args.end_date or today_
    if end < start:
        return {
            "ok": False,
            "error": "end_date must be on or after start_date",
        }

    response = await analytics_service.category_breakdown(
        session,
        user_id,
        date_from=start,
        date_to=end,
        transaction_type=args.transaction_type,
        limit=args.limit,
    )
    # `items` are categories, biggest first. The categories past the limit
    # come back as one sum in `rest`, never as an item: listed with the
    # categories it reads as one of them ("Housing, Food, Other") even
    # when it is bigger than the ones above it.
    items: list[dict[str, Any]] = [
        {
            "category_id": str(item.category_id) if item.category_id else None,
            "category": item.category_name,
            "amount": item.amount,
            "percentage": item.percentage,
        }
        for item in response.items
        if not item.is_rest
    ]
    rest = next((item for item in response.items if item.is_rest), None)
    count = len(items) + (rest.categories if rest else 0)
    summary = (
        f"{args.transaction_type.title()} breakdown {start} → "
        f"{end}: total {response.total:.2f} across "
        f"{count} categor{'ies' if count != 1 else 'y'}"
    )
    result: dict[str, Any] = {
        "summary": summary,
        "items": items,
        "rest": (
            {
                "categories": rest.categories,
                "amount": rest.amount,
                "percentage": rest.percentage,
                "note": (
                    f"The {rest.categories} smaller categories not listed in items, "
                    "added together. Not a category."
                ),
            }
            if rest
            else None
        ),
        "total": response.total,
        "transaction_type": args.transaction_type,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    }
    if not args.compare_to_previous:
        return result

    today = await local_time.today_of(session, user_id)
    prev_start, prev_end = _previous_window(start, end, today)
    previous = await analytics_service.category_breakdown(
        session,
        user_id,
        date_from=prev_start,
        date_to=prev_end,
        transaction_type=args.transaction_type,
        # Unlimited-ish: we're joining by name, so a truncated previous
        # window would fake a "new category" for anything that fell off
        # the tail. 25 is the service's own ceiling.
        limit=25,
    )
    prev_by_name = {i.category_name: i.amount for i in previous.items if not i.is_rest}
    for item in items:
        prev_amount = prev_by_name.get(str(item["category"]), 0.0)
        delta = round(float(item["amount"]) - prev_amount, 2)
        item["previous_amount"] = prev_amount
        item["delta"] = delta
        item["delta_pct"] = round(delta / prev_amount * 100, 1) if prev_amount else None

    total_delta = round(response.total - previous.total, 2)
    result.update(
        {
            "previous_total": previous.total,
            "previous_start_date": prev_start.isoformat(),
            "previous_end_date": prev_end.isoformat(),
            "total_delta": total_delta,
            "total_delta_pct": (
                round(total_delta / previous.total * 100, 1) if previous.total else None
            ),
        }
    )
    direction = "up" if total_delta > 0 else "down" if total_delta < 0 else "flat"
    result["summary"] = (
        f"{summary} — {direction} {abs(total_delta):.2f} vs {prev_start} → {prev_end}"
    )
    # The month so far was compared with the same days of the month
    # before. The whole of that month is the other number people mean by
    # "last month", so it comes along.
    month_end = prev_start.replace(day=calendar.monthrange(prev_start.year, prev_start.month)[1])
    if _is_month_so_far(start, end, today):
        whole = await analytics_service.category_breakdown(
            session,
            user_id,
            date_from=prev_start,
            date_to=month_end,
            transaction_type=args.transaction_type,
            limit=1,
        )
        result["previous_month_total"] = whole.total
        result["previous_month"] = prev_start.strftime("%Y-%m")
        result["summary"] += f"; all of {prev_start:%B}: {whole.total:.2f}"
    return result


# ---------------------------------------------------------------------------
# 7. spending_trend
# ---------------------------------------------------------------------------


class SpendingTrendArgs(BaseModel):
    months: int = Field(
        default=6,
        ge=1,
        le=24,
        description="Number of trailing months to include (1-24).",
    )


async def spending_trend(
    args: SpendingTrendArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    response = await analytics_service.spending_trend(session, user_id, months=args.months)
    points = [
        {
            "month": p.month,
            "income": p.income,
            "expense": p.expense,
            "net": p.net,
        }
        for p in response.months
    ]
    if points:
        first, last = points[0]["month"], points[-1]["month"]
        summary = f"Trend over {args.months} months ({first} → {last})"
    else:
        summary = f"No activity in the last {args.months} months"
    return {"summary": summary, "points": points, "count": len(points)}


# ---------------------------------------------------------------------------
# 8. search_merchants
# ---------------------------------------------------------------------------


class SearchMerchantsArgs(BaseModel):
    query: str = Field(
        ...,
        min_length=1,
        max_length=80,
        description="Substring to match (case-insensitive).",
    )
    limit: int = Field(default=10, ge=1, le=25)


async def search_merchants(
    args: SearchMerchantsArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    """Distinct merchant names matching the query. No service wrapper for
    this — single query, single consumer. The planner uses this to resolve
    fuzzy references like "MacBook" → "Apple Store" before chaining into
    a list_transactions or propose_distribute_transaction call (P5)."""
    pattern = f"%{args.query.strip()}%"
    stmt = (
        select(Transaction.merchant_name)
        .where(
            Transaction.user_id == user_id,
            Transaction.merchant_name.ilike(pattern),
        )
        .distinct()
        .order_by(Transaction.merchant_name)
        .limit(args.limit)
    )
    rows = (await session.execute(stmt)).scalars().all()
    items = list(rows)
    summary = (
        f"Found {len(items)} merchant{'s' if len(items) != 1 else ''} matching '{args.query}'"
    )
    return {"summary": summary, "items": items, "count": len(items)}


# ---------------------------------------------------------------------------
# 9. monthly_summary
# ---------------------------------------------------------------------------


class MonthlySummaryArgs(BaseModel):
    month: dated.LookupMonth = Field(
        default=None,
        pattern=_MONTH_PATTERN,
        json_schema_extra=dated.described("The month. Omit for this month."),
    )


async def monthly_summary(
    args: MonthlySummaryArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    month = args.month or (await local_time.today_of(session, user_id)).strftime("%Y-%m")
    response = await analytics_service.monthly_summary(session, user_id, month=month)
    summary = (
        f"{month}: income {response.income:.2f}, "
        f"expense {response.expense:.2f}, net {response.net:.2f} "
        f"across {response.transaction_count} transactions"
    )
    return {
        "summary": summary,
        "month": response.month,
        "income": response.income,
        "expense": response.expense,
        "net": response.net,
        "transaction_count": response.transaction_count,
    }


# ---------------------------------------------------------------------------
# 10. budget_contributions
# ---------------------------------------------------------------------------


class BudgetContributionsArgs(BaseModel):
    month: dated.RequiredMonth = Field(
        ..., pattern=_MONTH_PATTERN, json_schema_extra=dated.described("The month.")
    )
    category: str | None = Field(
        default=None,
        description=(
            "Category name to drill into. Omit for the user's overall (cross-category) budget."
        ),
    )


async def budget_contributions(
    args: BudgetContributionsArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    """Every transaction slice behind one budget bar for one month.

    This is the "why is my food budget at 140%" tool. Distributed
    purchases show only the slice that lands in the requested month, with
    ``source_amount`` + ``distribution_months`` alongside, so the reply
    can say "₹10,333 of a ₹62,000 MacBook spread over 6 months" rather
    than blaming the whole purchase on one month.
    """
    category_id: uuid.UUID | None = None
    if args.category:
        category = await resolve_category(session, user_id, args.category)
        if category is None:
            return {
                "ok": False,
                "error": (
                    f"No category matches '{args.category}'. Call "
                    "list_categories to see the valid names, then retry."
                ),
            }
        category_id = category.id

    response = await analytics_service.budget_contributions(
        session, user_id, month=args.month, category_id=category_id
    )
    items = [
        {
            "transaction_id": str(i.transaction_id),
            "merchant": i.merchant_name,
            "occurred_at": i.occurred_at.isoformat(),
            "contribution": i.contribution,
            "source_amount": i.source_amount,
            "is_distributed": i.is_distributed,
            "distribution_months": i.distribution_months,
        }
        for i in response.items
    ]
    distributed = sum(1 for i in items if i["is_distributed"])
    summary = (
        f"{response.category_name} · {args.month}: {response.total:.2f} "
        f"from {len(items)} transaction{'s' if len(items) != 1 else ''}"
        + (f" ({distributed} distributed)" if distributed else "")
    )
    return {
        "summary": summary,
        "month": response.month,
        "category": response.category_name,
        "total": response.total,
        "items": items,
        "count": len(items),
    }


# ---------------------------------------------------------------------------
# 11. list_categories
# ---------------------------------------------------------------------------


class ListCategoriesArgs(BaseModel):
    """No filters — the user's own categories plus the shared defaults."""


async def list_categories(
    _args: ListCategoriesArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    categories = await category_service.list_categories(session, user_id)
    items = [
        {
            "id": str(c.id),
            "name": c.name,
            "icon": c.icon,
            "is_default": c.is_default,
            "is_custom": c.user_id is not None,
        }
        for c in categories
    ]
    summary = f"{len(items)} categor{'ies' if len(items) != 1 else 'y'} available"
    return {"summary": summary, "items": items, "count": len(items)}


# ---------------------------------------------------------------------------
# 12. list_insights
# ---------------------------------------------------------------------------


class ListInsightsArgs(BaseModel):
    status: str | None = Field(
        default=None,
        description="'new', 'seen', or 'dismissed'. Omit for all.",
    )
    limit: int = Field(default=10, ge=1, le=25)


async def list_insights(
    args: ListInsightsArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    """Insights the nightly engine already generated for this user.

    Read-only: this never triggers generation. If the list is empty the
    right reply is "nothing flagged yet", not a fabricated observation.
    """
    insights = await insight_service.list_for_user(
        session, user_id, status=args.status, limit=args.limit
    )
    items = [
        {
            "id": str(i.id),
            "type": i.insight_type,
            "title": i.title,
            "description": i.description,
            "impact_value": i.impact_value,
            "impact_percentage": i.impact_percentage,
            "category": i.category,
            "status": i.status,
        }
        for i in insights
    ]
    summary = f"{len(items)} insight{'s' if len(items) != 1 else ''}"
    return {"summary": summary, "items": items, "count": len(items)}


# ---------------------------------------------------------------------------
# 13. prepare_export
# ---------------------------------------------------------------------------


class PrepareExportArgs(dated.InPeriod):
    format: str = Field(
        ...,
        description=("'csv' for a transaction export, or 'pdf' for a monthly summary report."),
    )
    month: dated.LookupMonth = Field(
        default=None,
        pattern=_MONTH_PATTERN,
        json_schema_extra=dated.described(
            "pdf only: the month (defaults to this month). csv takes period."
        ),
    )

    @model_validator(mode="after")
    def _one_kind_of_date(self) -> PrepareExportArgs:
        """A csv covers a period and a pdf one month: a date the export
        wouldn't use is turned into one it does, or refused, so the result
        never reports a span the file doesn't cover."""
        fmt = self.format.strip().lower()
        if fmt == "csv" and self.month is not None:
            if self.start_date is not None or self.end_date is not None:
                raise ValueError("a csv takes period only: pass the period, not month.")
            first = date.fromisoformat(f"{self.month}-01")
            last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
            self.start_date, self.end_date, self.month = first, last, None
        if fmt == "pdf" and (self.start_date is not None or self.end_date is not None):
            start, end = self.start_date, self.end_date
            if (
                self.month is not None
                or start is None
                or end is None
                or start.day != 1
                or start.strftime("%Y-%m") != end.strftime("%Y-%m")
                # The whole month, or this month up to today: never part of one.
                or (
                    end.day != calendar.monthrange(end.year, end.month)[1]
                    and end < date.today() - timedelta(days=1)
                )
            ):
                raise ValueError("a pdf report covers one month: pass month only.")
            self.month, self.start_date, self.end_date = start.strftime("%Y-%m"), None, None
        return self


async def prepare_export(
    args: PrepareExportArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    """Hand the UI a download descriptor — it does NOT build the file.

    Generating a CSV/PDF inside the planning loop would push bytes the
    model can't read through the tape and stall the turn. Instead we
    return the endpoint + params; the frontend renders a download chip
    that fetches with the user's own auth.
    """
    fmt = args.format.strip().lower()
    if fmt not in {"csv", "pdf"}:
        return {
            "ok": False,
            "error": f"Unsupported export format '{args.format}'; use 'csv' or 'pdf'.",
        }

    if fmt == "csv":
        if args.start_date and args.end_date and args.end_date < args.start_date:
            return {
                "ok": False,
                "error": "end_date must be on or after start_date",
            }
        params: dict[str, Any] = {}
        if args.start_date:
            params["date_from"] = args.start_date.isoformat()
        if args.end_date:
            params["date_to"] = args.end_date.isoformat()
        window = (
            f" ({args.start_date} → {args.end_date})" if args.start_date and args.end_date else ""
        )
        return {
            "summary": f"Transaction CSV ready to download{window}",
            "export": {
                "format": "csv",
                "path": "/exports/transactions.csv",
                "params": params,
                "label": f"Download transactions CSV{window}",
            },
        }

    month = args.month or (await local_time.today_of(session, user_id)).strftime("%Y-%m")
    return {
        "summary": f"Monthly summary PDF ready to download ({month})",
        "export": {
            "format": "pdf",
            "path": "/exports/summary.pdf",
            "params": {"month": month},
            "label": f"Download {month} summary PDF",
        },
    }
