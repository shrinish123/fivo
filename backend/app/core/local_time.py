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

# What a user's timezone is until a device says otherwise (the column's default).
DEFAULT_TIMEZONE = "UTC"


def zone(name: str | None) -> ZoneInfo:
    """The named timezone, or UTC for a missing or unknown name."""
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return _UTC


def is_known(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return False
    return True


# Chrome still reports these zones by the names they had before they were
# renamed. Both names count the same days; the current one is what
# Settings lists.
_RENAMED = {
    "Asia/Calcutta": "Asia/Kolkata",
    "Asia/Katmandu": "Asia/Kathmandu",
    "Asia/Rangoon": "Asia/Yangon",
    "Asia/Saigon": "Asia/Ho_Chi_Minh",
    "Europe/Kiev": "Europe/Kyiv",
    "Atlantic/Faeroe": "Atlantic/Faroe",
    "America/Buenos_Aires": "America/Argentina/Buenos_Aires",
}


def current_name(name: str | None) -> str | None:
    """A device's timezone under the name it goes by today."""
    return _RENAMED.get(name, name) if name else None


# How a device with no real location spells UTC.
_NOWHERE = frozenset({DEFAULT_TIMEZONE, "Etc/UTC", "GMT", "Etc/GMT"})


def settles(name: str | None) -> bool:
    """Whether a device's timezone settles an account's. UTC doesn't: it
    is what servers and headless browsers report, so it says nothing
    about where the person is."""
    return name is not None and name not in _NOWHERE and is_known(name)


async def take_device_timezone(session: AsyncSession, user: User, name: str | None) -> None:
    """An account whose timezone isn't settled counts its days in UTC,
    so "today" is wrong for most of the world. The first device that
    says where it is settles it; the app says so on every request, so
    someone who stays signed in for months is covered too. A timezone
    chosen in Settings (UTC included) is left alone."""
    name = current_name(name)
    if user.timezone_set or name is None or not settles(name):
        return
    user.timezone = name
    user.timezone_set = True
    await session.flush()
    await session.refresh(user)  # updated_at is set by the database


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
