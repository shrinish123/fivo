"""The logging streak: how many days in a row the user kept their day logged.

A day counts when it has at least one transaction (however it was logged,
including back-filling it later) or a completed daily check-in call, so
"nothing spent today" on a call still counts. When the daily call runs on
chosen weekdays only, the other days neither count nor break the streak.
Today never breaks it: until the day is logged, the streak is still
yesterday's.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Literal

from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.transaction import Transaction
from app.models.user import User
from app.models.voice_call import VoiceCall
from app.services.voice_call_service import _local_day_bounds, local_now

# How far back a streak (and the best one) is looked for.
LOOKBACK_DAYS = 400
# Days drawn on the Home card.
RECENT_DAYS = 14

DayStatus = Literal["done", "missed", "off", "today", "before"]


def is_off_day(user: User, day: date) -> bool:
    """A weekday the daily call doesn't run on — skipped, not missed."""
    return user.daily_call_enabled and not user.daily_call_days & (1 << day.weekday())


async def logged_days(session: AsyncSession, user: User, since: date) -> set[date]:
    start, _ = _local_day_bounds(user, since)
    local_day = cast(func.timezone(user.timezone or "UTC", Transaction.occurred_at), Date)
    txn_days = await session.execute(
        select(local_day)
        .where(Transaction.user_id == user.id, Transaction.occurred_at >= start)
        .distinct()
    )
    call_days = await session.execute(
        select(VoiceCall.call_date)
        .where(
            VoiceCall.user_id == user.id,
            VoiceCall.kind == "daily",
            VoiceCall.status == "completed",
            VoiceCall.call_date >= since,
        )
        .distinct()
    )
    return set(txn_days.scalars()) | set(call_days.scalars())


def summarize(user: User, logged: set[date], today: date) -> dict[str, Any]:
    """Current and best streak plus the last RECENT_DAYS, oldest first."""
    since = today - timedelta(days=LOOKBACK_DAYS)

    current = 0
    day = today if today in logged else today - timedelta(days=1)
    while day >= since:
        if day in logged:
            current += 1
        elif not is_off_day(user, day):
            break
        day -= timedelta(days=1)

    best = run = 0
    day = since
    while day <= today:
        if day in logged:
            run += 1
            best = max(best, run)
        elif not is_off_day(user, day) and day != today:
            run = 0
        day += timedelta(days=1)

    # Days before the account existed aren't "missed" (seeded or imported
    # history still shows as done).
    joined = local_now(user, user.created_at).date() if user.created_at else None

    def status(d: date) -> DayStatus:
        if d in logged:
            return "done"
        if joined and d < joined:
            return "before"
        if d == today:
            return "today"
        return "off" if is_off_day(user, d) else "missed"

    recent = [today - timedelta(days=i) for i in range(RECENT_DAYS - 1, -1, -1)]
    return {
        "current": current,
        "best": best,
        "today_done": today in logged,
        "days": [{"date": d, "status": status(d)} for d in recent],
    }


async def get_streak(session: AsyncSession, user: User) -> dict[str, Any]:
    today = local_now(user).date()
    logged = await logged_days(session, user, today - timedelta(days=LOOKBACK_DAYS))
    return summarize(user, logged, today)


async def missed_yesterday(session: AsyncSession, user: User) -> bool:
    """Yesterday was a call day, after signup, with nothing logged — the
    next call offers to catch it up (part of the missed-calls opt-in)."""
    yesterday = local_now(user).date() - timedelta(days=1)
    joined = local_now(user, user.created_at).date() if user.created_at else None
    if is_off_day(user, yesterday) or (joined and yesterday < joined):
        return False
    return yesterday not in await logged_days(session, user, yesterday)


async def streak_line(session: AsyncSession, user: User) -> str | None:
    """One line for the daily call's context, or None when there's nothing
    worth saying. The brief tells the agent to use it once, at goodbye."""
    streak = await get_streak(session, user)
    n = streak["current"]
    if streak["today_done"]:
        return f"Logging streak: {n} day{'s' if n != 1 else ''} in a row, today included."
    if n == 0:
        return "Logging streak: none running; finishing this call starts one."
    return (
        f"Logging streak: {n} day{'s' if n != 1 else ''} in a row before today; "
        f"finishing this call makes it {n + 1}."
    )


STATS_DAYS = 30
# A call that rang: picked up, or not. (Cancelled web calls and dial errors
# never reached the user.)
_RANG = ("completed", "no-answer", "busy", "failed")


async def call_stats(session: AsyncSession, user: User, days: int = STATS_DAYS) -> dict[str, Any]:
    """How the calls are going over the last `days` local days: answer
    rate, call length, items logged per call, days with something logged.
    Shown only when users.call_stats_enabled; computed either way."""
    today = local_now(user).date()
    since = today - timedelta(days=days - 1)
    calls = (
        await session.execute(
            select(
                VoiceCall.id, VoiceCall.kind, VoiceCall.status, VoiceCall.duration_seconds
            ).where(
                VoiceCall.user_id == user.id,
                VoiceCall.call_date >= since,
                VoiceCall.status.in_(_RANG),
            )
        )
    ).all()
    answered = [c for c in calls if c.status == "completed"]
    items = 0
    if answered:
        items = (
            await session.scalar(
                select(func.count())
                .select_from(Transaction)
                .where(
                    Transaction.user_id == user.id,
                    Transaction.voice_call_id.in_([c.id for c in answered]),
                )
            )
        ) or 0
    lengths = [c.duration_seconds for c in answered if c.duration_seconds]
    logged = {d for d in await logged_days(session, user, since) if d <= today}
    return {
        "days": days,
        "calls": len(calls),
        "answered": len(answered),
        "answer_rate": round(len(answered) / len(calls), 2) if calls else None,
        "avg_seconds": round(sum(lengths) / len(lengths)) if lengths else None,
        "items_logged": items,
        "items_per_call": round(items / len(answered), 1) if answered else None,
        "days_logged": len(logged),
        "by_kind": {
            kind: sum(1 for c in answered if c.kind == kind)
            for kind in ("daily", "review", "reminder")
        },
    }
