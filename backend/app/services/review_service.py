"""The weekly review call: what Fivo recaps, and the goal the user sets.

A review looks at the last seven local days next to the seven before,
says how last week's goal went, and asks the user for a goal for the next
seven days (`set_goal`, from the `set_weekly_goal` tool). Daily calls then
speak to the active goal (`goal_line`) — that follow-through is the point:
logging turns into accountability.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.category import Category
from app.models.transaction import Transaction
from app.models.user import User
from app.models.voice_call import VoiceCall
from app.models.weekly_goal import WeeklyGoal
from app.services.voice_call_service import (
    CallToolError,
    _local_day_bounds,
    _money,
    local_now,
)

WEEK = 7

# What the agent may say for "all spending" instead of a category.
_OVERALL = {"", "all", "overall", "total", "everything", "spending", "all spending", "none"}


@dataclass(frozen=True)
class Window:
    start: date  # inclusive
    end: date  # inclusive


def last_seven(today: date) -> Window:
    return Window(today - timedelta(days=WEEK - 1), today)


def seven_before(today: date) -> Window:
    return Window(today - timedelta(days=2 * WEEK - 1), today - timedelta(days=WEEK))


async def _expense_rows(
    session: AsyncSession, user: User, window: Window, category_id: uuid.UUID | None = None
) -> list[tuple[str, Decimal]]:
    """(category, total) for expenses in the window, biggest first."""
    start, _ = _local_day_bounds(user, window.start)
    _, end = _local_day_bounds(user, window.end)
    total = func.sum(Transaction.amount).label("total")
    query = (
        select(func.coalesce(Category.name, "Uncategorized"), total)
        .select_from(Transaction)
        .outerjoin(Category, Transaction.category_id == Category.id)
        .where(
            Transaction.user_id == user.id,
            Transaction.transaction_type == "expense",
            Transaction.occurred_at >= start,
            Transaction.occurred_at < end,
        )
        .group_by(Category.name)
        .order_by(desc(total))
    )
    if category_id is not None:
        query = query.where(Transaction.category_id == category_id)
    return [(name, Decimal(amount)) for name, amount in (await session.execute(query)).all()]


async def _biggest(
    session: AsyncSession, user: User, window: Window
) -> tuple[str, Decimal] | None:
    start, _ = _local_day_bounds(user, window.start)
    _, end = _local_day_bounds(user, window.end)
    row = (
        await session.execute(
            select(Transaction.merchant_name, Transaction.amount)
            .where(
                Transaction.user_id == user.id,
                Transaction.transaction_type == "expense",
                Transaction.occurred_at >= start,
                Transaction.occurred_at < end,
            )
            .order_by(desc(Transaction.amount))
            .limit(1)
        )
    ).first()
    return (row[0], Decimal(row[1])) if row else None


async def _days_logged(session: AsyncSession, user: User, window: Window) -> int:
    start, _ = _local_day_bounds(user, window.start)
    _, end = _local_day_bounds(user, window.end)
    stamps = (
        await session.execute(
            select(Transaction.occurred_at).where(
                Transaction.user_id == user.id,
                Transaction.occurred_at >= start,
                Transaction.occurred_at < end,
            )
        )
    ).scalars()
    tz = local_now(user).tzinfo
    return len({stamp.astimezone(tz).date() for stamp in stamps})


async def _category(session: AsyncSession, user: User, spoken: str | None) -> Category | None:
    """The category a spoken goal names; None means all spending."""
    name = (spoken or "").strip().lower()
    if name in _OVERALL:
        return None
    categories = (
        (
            await session.execute(
                select(Category).where(
                    (Category.user_id.is_(None)) | (Category.user_id == user.id)
                )
            )
        )
        .scalars()
        .all()
    )
    for c in categories:
        if c.name.lower() == name:
            return c
    # "food" → Food & Dining, "travel" → Travel, "cabs" stays unmatched.
    for c in categories:
        words = c.name.lower().replace("&", " ").split()
        if name in words or any(w.startswith(name) or name.startswith(w) for w in words):
            return c
    raise CallToolError(f"No category called '{spoken}'")


def goal_label(category: str | None, amount: Decimal) -> str:
    return f"{category or 'total spending'} under {_money(amount)}"


async def active_goal(
    session: AsyncSession, user: User, day: date | None = None
) -> WeeklyGoal | None:
    day = day or local_now(user).date()
    return (
        await session.execute(
            select(WeeklyGoal)
            .where(
                WeeklyGoal.user_id == user.id,
                WeeklyGoal.start_date <= day,
                WeeklyGoal.end_date >= day,
            )
            .order_by(desc(WeeklyGoal.start_date))
            .limit(1)
        )
    ).scalar_one_or_none()


async def latest_goal(session: AsyncSession, user: User) -> WeeklyGoal | None:
    """The newest goal that hasn't ended: running, or just set on a review
    and starting tomorrow (what the app shows)."""
    today = local_now(user).date()
    return (
        await session.execute(
            select(WeeklyGoal)
            .where(WeeklyGoal.user_id == user.id, WeeklyGoal.end_date >= today)
            .order_by(desc(WeeklyGoal.start_date))
            .limit(1)
        )
    ).scalar_one_or_none()


async def goal_progress(session: AsyncSession, user: User, goal: WeeklyGoal) -> dict[str, Any]:
    today = local_now(user).date()
    category = await session.get(Category, goal.category_id) if goal.category_id else None
    upto = min(today, goal.end_date)
    rows = (
        await _expense_rows(session, user, Window(goal.start_date, upto), goal.category_id)
        if upto >= goal.start_date
        else []
    )
    spent = sum((amount for _, amount in rows), Decimal(0))
    amount = Decimal(goal.amount)
    return {
        "label": goal_label(category.name if category else None, amount),
        "category": category.name if category else None,
        "amount": float(amount),
        "spent": float(spent),
        "left": float(max(Decimal(0), amount - spent)),
        "days_left": max(0, (goal.end_date - today).days),
        "start_date": goal.start_date.isoformat(),
        "end_date": goal.end_date.isoformat(),
        "is_over": spent > amount,
        "is_finished": today > goal.end_date,
        "is_upcoming": today < goal.start_date,
    }


async def goal_line(session: AsyncSession, user: User) -> str | None:
    """One line for the daily call's context, or None with no active goal."""
    goal = await active_goal(session, user)
    if goal is None:
        return None
    p = await goal_progress(session, user, goal)
    state = (
        f"over by {_money(p['spent'] - p['amount'])}"
        if p["is_over"]
        else f"{_money(p['left'])} left"
    )
    return (
        f"Weekly goal: {p['label']}. Spent {_money(p['spent'])} so far, {state}, "
        f"{p['days_left']} day(s) to go."
    )


async def _last_goal(session: AsyncSession, user: User, today: date) -> WeeklyGoal | None:
    """The goal the review should report on: the latest that has started."""
    return (
        await session.execute(
            select(WeeklyGoal)
            .where(WeeklyGoal.user_id == user.id, WeeklyGoal.start_date <= today)
            .order_by(desc(WeeklyGoal.start_date))
            .limit(1)
        )
    ).scalar_one_or_none()


def _round_down(amount: Decimal, step: int = 100) -> Decimal:
    return Decimal(int(amount // step) * step)


async def recap(session: AsyncSession, user: User) -> dict[str, Any]:
    today = local_now(user).date()
    week, prior = last_seven(today), seven_before(today)
    rows = await _expense_rows(session, user, week)
    prior_rows = await _expense_rows(session, user, prior)
    total = sum((a for _, a in rows), Decimal(0))
    prior_total = sum((a for _, a in prior_rows), Decimal(0))
    change = None if prior_total == 0 else round(float((total - prior_total) / prior_total * 100))
    top = [{"category": name, "amount": float(amount)} for name, amount in rows[:3]]
    biggest = await _biggest(session, user, week)
    days = await _days_logged(session, user, week)
    last = await _last_goal(session, user, today)
    last_progress = await goal_progress(session, user, last) if last else None

    # A goal to offer: the top category, about 15% under this week.
    suggestion: dict[str, Any] | None = None
    if rows and rows[0][0] != "Uncategorized" and rows[0][1] >= 500:
        name, amount = rows[0]
        suggestion = {"category": name, "amount": float(_round_down(amount * Decimal("0.85")))}

    parts = [f"Last 7 days the user spent {_money(total)}."]
    if change is not None:
        parts.append(
            f"That's {abs(change)}% {'more' if change > 0 else 'less'} than the 7 days before"
            f" ({_money(prior_total)})."
        )
    if top:
        parts.append(
            "Biggest categories: "
            + ", ".join(f"{name} {_money(amount)}" for name, amount in rows[:3])
            + "."
        )
    if biggest:
        parts.append(f"Biggest single spend: {biggest[0]} {_money(biggest[1])}.")
    parts.append(f"They logged something on {days} of the last 7 days.")
    if last_progress:
        verdict = "missed it" if last_progress["is_over"] else "kept to it"
        if not last_progress["is_finished"]:
            verdict += " so far (it's still running)"
        parts.append(
            f"Their goal ({last_progress['label']}): spent {_money(last_progress['spent'])}, "
            f"{verdict}."
        )
    else:
        parts.append("They had no weekly goal yet.")
    if suggestion:
        parts.append(
            "A fair goal to suggest: "
            f"{suggestion['category']} under {_money(suggestion['amount'])} for the next 7 days."
        )

    return {
        "summary": " ".join(parts),
        "total": float(total),
        "prior_total": float(prior_total),
        "change_pct": change,
        "top": top,
        "biggest": {"merchant": biggest[0], "amount": float(biggest[1])} if biggest else None,
        "days_logged": days,
        "last_goal": last_progress,
        "suggestion": suggestion,
    }


def review_opener(data: dict[str, Any], language: str) -> str:
    top = data["top"][0]["category"] if data["top"] else None
    total = _money(data["total"])
    if language == "hi":
        lead = f"इस हफ़्ते {total} रुपये खर्च हुए" + (f", सबसे ज़्यादा {top} पर" if top else "")
        return f"{lead}। हफ़्ता कैसा रहा?"
    lead = f"Your week in one line: {total} rupees spent" + (f", mostly on {top}" if top else "")
    return f"{lead}. How did the week feel?"


async def set_goal(
    session: AsyncSession,
    call: VoiceCall,
    user: User,
    category: str | None,
    amount: float,
) -> dict[str, Any]:
    if amount <= 0:
        raise CallToolError("The goal needs an amount above zero")
    found = await _category(session, user, category)
    today = local_now(user).date()
    start = today + timedelta(days=1)
    end = start + timedelta(days=WEEK - 1)
    goal = (
        await session.execute(
            select(WeeklyGoal).where(WeeklyGoal.user_id == user.id, WeeklyGoal.start_date == start)
        )
    ).scalar_one_or_none()
    if goal is None:
        goal = WeeklyGoal(user_id=user.id, start_date=start, end_date=end)
        session.add(goal)
    goal.category_id = found.id if found else None
    goal.amount = Decimal(str(amount))
    goal.call_id = call.id
    await session.flush()
    label = goal_label(found.name if found else None, goal.amount)
    return {
        "ok": True,
        "goal": label,
        "summary": f"Goal set: {label}, from tomorrow to {end.strftime('%A')}.",
    }
