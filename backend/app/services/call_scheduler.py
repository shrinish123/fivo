"""In-process scheduler for the daily check-in call.

Runs as a background task inside the API process (Render has no separate
worker; an external pinger keeps the instance awake). Every tick it finds
users whose local call time has arrived and dials each one once.

"Once per day" is enforced by the database, not by this loop: the
``uq_voice_calls_scheduled_per_day`` partial unique index rejects a second
scheduled row for the same user + local date, so overlapping ticks,
restarts, or two instances can't double-call anyone. Retries of a missed
call lean on ``uq_voice_calls_retry_per_day`` the same way.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_factory
from app.models.loan import Loan
from app.models.user import User
from app.models.voice_call import VoiceCall
from app.services import bolna_client, voice_call_service

logger = logging.getLogger(__name__)

TICK_SECONDS = 60
# A call that's overdue by more than this is skipped for the day — after
# a long outage we'd rather miss one call than ring someone at midnight.
DIAL_WINDOW = timedelta(hours=2)


def is_due(user: User, now: datetime) -> bool:
    if user.daily_call_time is None:
        return False
    local = voice_call_service.local_now(user, now)
    if not user.daily_call_days & (1 << local.weekday()):
        return False  # not one of their call days
    scheduled = local.replace(
        hour=user.daily_call_time.hour,
        minute=user.daily_call_time.minute,
        second=0,
        microsecond=0,
    )
    return scheduled <= local < scheduled + DIAL_WINDOW


# The weekly review's slot when the user hasn't picked one.
DEFAULT_REVIEW_TIME = time(19, 0)


def is_review_due(user: User, now: datetime) -> bool:
    local = voice_call_service.local_now(user, now)
    if local.weekday() != user.weekly_review_day:
        return False
    at = user.weekly_review_time or DEFAULT_REVIEW_TIME
    scheduled = local.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
    return scheduled <= local < scheduled + DIAL_WINDOW


async def run_due_calls(session: AsyncSession, now: datetime | None = None) -> int:
    """Dial every user whose call is due and who hasn't been called today.
    Returns the number of calls placed (attempted)."""
    now = now or datetime.now(UTC)
    users = (
        (
            await session.execute(
                select(User).where(
                    User.is_active.is_(True),
                    User.daily_call_enabled.is_(True),
                    User.phone_number.is_not(None),
                    User.daily_call_time.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    )

    placed = 0
    for user in users:
        if not is_due(user, now):
            continue
        try:
            async with session.begin_nested():
                call = await voice_call_service.create_call(
                    session, user, trigger="scheduled", now=now
                )
        except IntegrityError:
            continue  # already called today
        await session.commit()
        await voice_call_service.dial(session, call, user)
        placed += 1
    return (
        placed
        + await run_due_reviews(session, now)
        + await run_due_reminders(session, now)
        + await run_due_retries(session, now)
    )


async def run_due_reviews(session: AsyncSession, now: datetime) -> int:
    """Weekly review calls, same once-per-day guard (the unique index is per
    kind, so the daily check-in and the review can share a Sunday)."""
    users = (
        (
            await session.execute(
                select(User).where(
                    User.is_active.is_(True),
                    User.weekly_review_enabled.is_(True),
                    User.phone_number.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    )
    placed = 0
    for user in users:
        if not is_review_due(user, now):
            continue
        try:
            async with session.begin_nested():
                call = await voice_call_service.create_call(
                    session, user, trigger="scheduled", kind="review", now=now
                )
        except IntegrityError:
            continue  # already reviewed today
        await session.commit()
        await voice_call_service.dial(session, call, user)
        placed += 1
    return placed


# A reminder rings at the user's daily call time, or this when they have none.
DEFAULT_REMINDER_TIME = time(19, 0)


def has_daily_call(user: User, now: datetime) -> bool:
    """Today's daily check-in is on — it brings up dues itself."""
    local = voice_call_service.local_now(user, now)
    return (
        user.daily_call_enabled
        and user.daily_call_time is not None
        and bool(user.daily_call_days & (1 << local.weekday()))
    )


def is_reminder_due(user: User, loan: Loan, now: datetime) -> bool:
    """The day before an installment (or the day after a missed one), at
    the call time, unless today's daily call covers it."""
    local = voice_call_service.local_now(user, now)
    days = (loan.next_due_date - local.date()).days
    if days not in (1, -1) or has_daily_call(user, now):
        return False
    at = user.daily_call_time or DEFAULT_REMINDER_TIME
    scheduled = local.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
    return scheduled <= local < scheduled + DIAL_WINDOW


async def run_due_reminders(session: AsyncSession, now: datetime) -> int:
    """EMI / card-bill reminder calls for loans with remind on. One call per
    user per day covers all their dues (uq_voice_calls_scheduled_per_day)."""
    rows = (
        await session.execute(
            select(Loan, User)
            .join(User, User.id == Loan.user_id)
            .where(
                User.is_active.is_(True),
                User.phone_number.is_not(None),
                Loan.is_active.is_(True),
                Loan.remind.is_(True),
            )
            .order_by(Loan.next_due_date)
        )
    ).all()
    placed = 0
    seen: set[object] = set()
    for loan, user in rows:
        if user.id in seen or not is_reminder_due(user, loan, now):
            continue
        seen.add(user.id)
        try:
            async with session.begin_nested():
                call = await voice_call_service.create_call(
                    session, user, trigger="scheduled", kind="reminder", now=now
                )
        except IntegrityError:
            continue  # already reminded today
        await session.commit()
        await voice_call_service.dial(session, call, user)
        placed += 1
    return placed


# Outcomes worth a second ring. "canceled"/"stopped" mean someone hung up
# or stopped it; "error"/"balance-low" won't fix themselves in 30 minutes.
RETRY_ON = frozenset({"no-answer", "busy", "failed"})
# No retry rings at or after this local time.
LATEST_RETRY = time(23, 0)
# A call still "dialing" this long after it was placed lost its final
# webhook; ask Bolna how it ended before deciding on a retry.
STALE_DIALING = timedelta(minutes=3)


async def run_due_retries(session: AsyncSession, now: datetime) -> int:
    """Ring once more for today's scheduled calls that went unanswered,
    call_retry_minutes after they ended. Opt-in (users.call_retry_enabled);
    one retry per call, never at or after LATEST_RETRY."""
    rows = (
        await session.execute(
            select(VoiceCall, User)
            .join(User, User.id == VoiceCall.user_id)
            .where(
                User.is_active.is_(True),
                User.call_retry_enabled.is_(True),
                User.phone_number.is_not(None),
                VoiceCall.trigger == "scheduled",
                VoiceCall.created_at >= now - timedelta(days=1),
                or_(
                    VoiceCall.status.in_(RETRY_ON),
                    (VoiceCall.status == "dialing") & (VoiceCall.created_at < now - STALE_DIALING),
                ),
            )
        )
    ).all()

    placed = 0
    for call, user in rows:
        local = voice_call_service.local_now(user, now)
        if call.call_date != local.date() or local.time() >= LATEST_RETRY:
            continue
        enabled = {
            "review": user.weekly_review_enabled,
            "reminder": True,  # loans.remind was on when it was placed
        }.get(call.kind, user.daily_call_enabled)
        if not enabled:
            continue
        if call.status == "dialing":
            await voice_call_service.sync_from_bolna(session, call)
            await session.commit()
            if call.status not in RETRY_ON:
                continue
        if now < call.updated_at + timedelta(minutes=user.call_retry_minutes):
            continue
        try:
            async with session.begin_nested():
                retry = await voice_call_service.create_call(
                    session,
                    user,
                    trigger="retry",
                    kind="review"
                    if call.kind == "review"
                    else "reminder"
                    if call.kind == "reminder"
                    else "daily",
                    now=now,
                )
        except IntegrityError:
            continue  # already retried today
        await session.commit()
        await voice_call_service.dial(session, retry, user)
        placed += 1
    return placed


async def scheduler_loop() -> None:
    logger.info("daily call scheduler started (tick=%ss)", TICK_SECONDS)
    while True:
        try:
            async with async_session_factory() as session:
                placed = await run_due_calls(session)
            if placed:
                logger.info("daily call scheduler placed %d call(s)", placed)
        except Exception:  # noqa: BLE001 - one bad tick must not kill the loop
            logger.exception("daily call scheduler tick failed")
        await asyncio.sleep(TICK_SECONDS)


def should_run() -> bool:
    from app.config import settings

    return settings.daily_call_scheduler_enabled and bolna_client.is_configured()
