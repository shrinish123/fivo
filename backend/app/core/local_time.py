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

from sqlalchemy import Date, cast, func, update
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
    except (ZoneInfoNotFoundError, ValueError):
        return _UTC


def is_known(name: str) -> bool:
    """Whether this server has the timezone. The name can come straight
    from a device: "Asia" is a directory here, not a zone (an OSError)."""
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return False
    return True


# Chrome reports these zones by the names they had before they were renamed
# (the ids CLDR still treats as canonical). Both names count the same days;
# the current one is what Settings lists, and what a server without the
# old aliases knows.
_RENAMED = {
    "Africa/Asmera": "Africa/Asmara",
    "America/Buenos_Aires": "America/Argentina/Buenos_Aires",
    "America/Catamarca": "America/Argentina/Catamarca",
    "America/Cordoba": "America/Argentina/Cordoba",
    "America/Jujuy": "America/Argentina/Jujuy",
    "America/Mendoza": "America/Argentina/Mendoza",
    "America/Coral_Harbour": "America/Atikokan",
    "America/Godthab": "America/Nuuk",
    "America/Indianapolis": "America/Indiana/Indianapolis",
    "America/Louisville": "America/Kentucky/Louisville",
    "Asia/Calcutta": "Asia/Kolkata",
    "Asia/Katmandu": "Asia/Kathmandu",
    "Asia/Rangoon": "Asia/Yangon",
    "Asia/Saigon": "Asia/Ho_Chi_Minh",
    "Atlantic/Faeroe": "Atlantic/Faroe",
    "Europe/Kiev": "Europe/Kyiv",
    "Pacific/Enderbury": "Pacific/Kanton",
    "Pacific/Ponape": "Pacific/Pohnpei",
    "Pacific/Truk": "Pacific/Chuuk",
}

# How a device with no real location spells UTC.
NOWHERE = frozenset({DEFAULT_TIMEZONE, "Etc/UTC", "GMT", "Etc/GMT"})


def device_zone(name: str | None) -> str | None:
    """A device's timezone as this server stores it: under its current
    name, or None when the server doesn't know it under either name. A
    device can report anything; that must never block a request."""
    if not name:
        return None
    current = _RENAMED.get(name)
    if current is not None and is_known(current):
        return current
    return name if is_known(name) else None


def settles(name: str | None) -> bool:
    """Whether a device's timezone (from :func:`device_zone`) settles an
    account's. UTC doesn't: it is what servers and headless browsers
    report, so it says nothing about where the person is."""
    return name is not None and name not in NOWHERE


async def take_device_timezone(session: AsyncSession, user: User, name: str | None) -> None:
    """An account whose timezone isn't settled counts its days in UTC,
    so "today" is wrong for most of the world. The first device that
    says where it is settles it; the app says so on every request, so
    someone who stays signed in for months is covered too. A timezone
    chosen in Settings (UTC included) is left alone.

    One conditional UPDATE, committed at once on the request's own
    session, before the endpoint runs:

    - a page's requests arrive together and all want to do this. The
      first wins; the rest match no row and wait only for that commit,
      not for as long as the first one's endpoint takes;
    - a request that read the user before Settings saved a timezone
      can't write over it;
    - work the endpoint starts in the background reads the new timezone;
    - no second connection is taken while this one is held.

    It stays committed even if the endpoint then refuses the request:
    where the device is doesn't depend on that.

    Call times the user saved keep their clock time (9 pm stays 9 pm,
    now in their own timezone), as when a timezone is picked in Settings.
    """
    from app.models.user import User

    name = device_zone(name)
    if user.timezone_set or user.timezone not in NOWHERE or name is None or not settles(name):
        return
    await session.execute(
        update(User)
        .where(User.id == user.id, User.timezone_set.is_(False), User.timezone.in_(NOWHERE))
        .values(timezone=name, timezone_set=True)
    )
    await session.commit()
    await session.refresh(user)  # another request, or Settings, may have settled it first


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
