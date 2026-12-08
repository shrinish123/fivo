"""The user's own calendar.

Timestamps are stored in UTC, but "today", "this month" and "3 December"
mean the user's local day. Everything that counts days or months goes
through here, in Python and in SQL, so a 1 am expense in India is not
filed under the day before.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import Date, cast, func
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from app.models.user import User

_UTC = ZoneInfo("UTC")


def zone(name: str | None) -> ZoneInfo:
    """The named timezone, or UTC for a missing or unknown name."""
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return _UTC


def is_known(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


def user_tz(user: User) -> ZoneInfo:
    return zone(user.timezone)


def local_now(user: User, now: datetime | None = None) -> datetime:
    return (now or datetime.now(UTC)).astimezone(user_tz(user))


def today_in(tz: ZoneInfo) -> date:
    return datetime.now(UTC).astimezone(tz).date()


def day_start(tz: ZoneInfo, day: date) -> datetime:
    """Midnight at the start of a local calendar day."""
    return datetime.combine(day, time.min, tzinfo=tz)


def local_day_bounds(user: User, day: date) -> tuple[datetime, datetime]:
    """[start, end) of a local calendar day, as aware datetimes."""
    start = day_start(user_tz(user), day)
    return start, start + timedelta(days=1)


def within_days(column: Any, tz: ZoneInfo, first: date | None, last: date | None) -> list[Any]:
    """Conditions keeping a timestamp column inside the local days
    ``first`` to ``last``, both included. Plain range comparisons, so an
    index on the column can serve them."""
    conditions: list[Any] = []
    if first is not None:
        conditions.append(column >= day_start(tz, first))
    if last is not None:
        conditions.append(column < day_start(tz, last + timedelta(days=1)))
    return conditions


def local_date(column: Any, tz: ZoneInfo) -> Any:
    """A timestamp column as the local calendar date, in SQL."""
    return cast(func.timezone(tz.key, column), Date)


def local_month(column: Any, tz: ZoneInfo) -> Any:
    """A timestamp column as the first day of its local month, in SQL."""
    return cast(func.date_trunc("month", func.timezone(tz.key, column)), Date)


async def tz_of(session: AsyncSession, user_id: uuid.UUID) -> ZoneInfo:
    """The user's timezone. The user is nearly always in the session
    already (loaded to authenticate the request), so this costs no query."""
    from app.models.user import User

    user = await session.get(User, user_id)
    return user_tz(user) if user is not None else _UTC


async def today_of(session: AsyncSession, user_id: uuid.UUID) -> date:
    return today_in(await tz_of(session, user_id))
