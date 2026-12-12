""" "Try Fivo" demo accounts: a seeded sandbox anyone can open without
signing up, so a visitor (a buildathon judge, say) sees a lived-in app and
can talk to Fivo in the browser straight away.

A demo account holds about a week of everyday Indian expenses, a monthly
budget that's mostly used, a subscription, and three past daily check-in
calls with their transcripts and the expenses they logged. It can't add a
phone number or be phoned (voice_call_service / users API check is_demo),
its web calls are capped, and it's deleted `demo_ttl_hours` after it's made.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.exceptions import AppException
from app.core.security import UNUSABLE_PASSWORD_HASH
from app.models.account import Account
from app.models.budget import Budget
from app.models.category import Category
from app.models.loan import Loan, LoanPayment, LoanPromise
from app.models.recurring import RecurringTransaction
from app.models.transaction import Transaction
from app.models.user import User
from app.models.voice_call import VoiceCall
from app.models.weekly_goal import WeeklyGoal
from app.schemas.user import TokenResponse
from app.services import auth_service

logger = logging.getLogger(__name__)

TIMEZONE = "Asia/Kolkata"
OPENING_BALANCE = Decimal("42000")
SALARY = Decimal("65000")
MONTHLY_BUDGET = Decimal("25000")
FOOD_BUDGET = Decimal("6000")


@dataclass(frozen=True)
class _Spend:
    days_ago: int
    at: str  # "HH:MM", local time
    merchant: str
    category: str
    amount: int
    method: str
    call: int | None = None  # index into _CALLS: logged on that call


# Three past evening calls; each logs the spends that point at it.
_CALLS: list[tuple[int, int, str]] = [
    (
        1,
        64,
        "assistant: Hi {name}, Fivo here! What did you spend on today?\n"
        "user: Metro in the morning, 45, and Swiggy for lunch, 289.\n"
        "assistant: Got it. Metro 45 and Swiggy 289. Anything else?\n"
        "user: Auto back home, 90.\n"
        "assistant: Auto 90. So that's metro 45, Swiggy 289 and auto 90. Shall I save these?\n"
        "user: Yes.\n"
        "assistant: Saved. You've spent 424 today, and food is at 61% of your monthly "
        "food budget with a week to go. Talk tomorrow!",
    ),
    (
        2,
        71,
        "assistant: Hi {name}, Fivo here! What did you spend on today?\n"
        "user: Chai and samosa, 45. Canteen lunch 120.\n"
        "assistant: Chai and samosa 45, canteen lunch 120. Anything else?\n"
        "user: Uber to the office, 214.\n"
        "assistant: Uber 214. That's three things: chai and samosa 45, lunch 120, "
        "Uber 214. Save them?\n"
        "user: Yes, save.\n"
        "assistant: Done. 379 today. Your Uber rides are adding up this week. Good night!",
    ),
    (
        4,
        52,
        "assistant: Hi {name}, Fivo here! What did you spend on today?\n"
        "user: Metro 45, Swiggy 265, and medicines from the pharmacy, 340.\n"
        "assistant: Metro 45, Swiggy 265, pharmacy 340. Shall I save all three?\n"
        "user: Yes.\n"
        "assistant: Saved. 650 today. Hope you feel better. Talk tomorrow!",
    ),
]

# Last Sunday's weekly review, and the food goal it set (still running), so
# the demo shows the review → goal → daily follow-up loop.
_REVIEW_DAYS_AGO = 6
# A daily call that went unanswered (no call on that day in _CALLS).
_MISSED_DAYS_AGO = 3
_REMINDER = (
    "assistant: Hi {name}, Fivo here! Quick reminder — your bike loan EMI of "
    "₹3,200 is due tomorrow. Will you be able to pay it?\n"
    "user: Yes, I'll pay it tomorrow morning.\n"
    "assistant: Noted: you'll pay the bike loan EMI by tomorrow. Thanks — have a "
    "good evening!"
)

_REVIEW = (
    "assistant: Hi {name}, Fivo here! Your week in one line: 9,850 rupees spent, mostly "
    "on food. How did the week feel?\n"
    "user: Honestly too much eating out. Swiggy almost every day.\n"
    "assistant: That tracks: food was 4,120, about a third more than the week before, and "
    "your biggest single spend was a 1,600 dinner. Was all of that worth it, or something "
    "you'd like to cut?\n"
    "user: The dinner was fine, the daily Swiggy wasn't.\n"
    "assistant: Then how about food under 3,500 for the next seven days?\n"
    "user: Yeah, let's do 3,500.\n"
    "assistant: Goal set: food under 3,500, from tomorrow to Saturday. I'll keep you posted "
    "on it in the daily calls. Have a good week!"
)
_GOAL_CATEGORY = "Food & Dining"
_GOAL_AMOUNT = Decimal("3500")

_SPENDS: list[_Spend] = [
    _Spend(0, "08:40", "Chai", "Food & Dining", 20, "cash"),
    _Spend(0, "09:15", "Metro", "Transport", 45, "upi"),
    _Spend(1, "08:50", "Metro", "Transport", 45, "upi", call=0),
    _Spend(1, "13:10", "Swiggy", "Food & Dining", 289, "upi", call=0),
    _Spend(1, "19:30", "Auto", "Transport", 90, "cash", call=0),
    _Spend(1, "20:40", "BigBasket groceries", "Food & Dining", 1240, "upi"),
    _Spend(2, "09:00", "Chai & samosa", "Food & Dining", 45, "cash", call=1),
    _Spend(2, "13:30", "Office canteen", "Food & Dining", 120, "upi", call=1),
    _Spend(2, "18:45", "Uber", "Transport", 214, "upi", call=1),
    _Spend(2, "22:10", "Zomato", "Food & Dining", 412, "upi"),
    _Spend(3, "10:00", "Electricity bill", "Utilities", 1450, "upi"),
    _Spend(3, "17:00", "Movie · PVR", "Entertainment", 560, "card"),
    _Spend(4, "08:45", "Metro", "Transport", 45, "upi", call=2),
    _Spend(4, "12:50", "Swiggy", "Food & Dining", 265, "upi", call=2),
    _Spend(4, "20:00", "Pharmacy", "Health", 340, "upi", call=2),
    _Spend(5, "11:30", "Amazon", "Shopping", 1299, "card"),
    _Spend(5, "19:00", "Dinner with friends", "Food & Dining", 850, "upi"),
    _Spend(6, "09:10", "Petrol", "Transport", 500, "upi"),
    _Spend(6, "14:00", "Haircut", "Other", 250, "cash"),
]


def _at(day: date, hhmm: str, tz: ZoneInfo) -> datetime:
    hour, minute = (int(p) for p in hhmm.split(":"))
    return datetime.combine(day, time(hour, minute), tzinfo=tz).astimezone(UTC)


async def cleanup_expired(session: AsyncSession) -> int:
    """Delete demo accounts older than the TTL; their data cascades."""
    cutoff = datetime.now(UTC) - timedelta(hours=settings.demo_ttl_hours)
    result = await session.execute(
        delete(User).where(User.is_demo.is_(True), User.created_at < cutoff)
    )
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


async def _guard(session: AsyncSession) -> None:
    """Demo on, expired accounts swept, and a cap on new ones per hour."""
    if not settings.demo_enabled:
        raise AppException(status_code=404, code="DEMO_DISABLED", message="The demo is off")
    removed = await cleanup_expired(session)
    if removed:
        logger.info("removed %d expired demo accounts", removed)

    hour_ago = datetime.now(UTC) - timedelta(hours=1)
    recent = await session.scalar(
        select(func.count())
        .select_from(User)
        .where(User.is_demo.is_(True), User.created_at > hour_ago)
    )
    if (recent or 0) >= settings.demo_accounts_per_hour:
        raise AppException(
            status_code=429,
            code="DEMO_BUSY",
            message="Lots of people are trying Fivo right now. Try again in a few minutes.",
        )


async def create_demo_lender(session: AsyncSession) -> TokenResponse:
    """ "Try the lender view": a loan officer on the shared demo branch."""
    from app.services import lender_service

    await _guard(session)
    staff = await lender_service.create_demo_staff(session)
    await session.refresh(staff)
    return auth_service._build_token_response(staff)  # noqa: SLF001


async def create_demo(session: AsyncSession) -> TokenResponse:
    from app.services import lender_service

    await _guard(session)

    tz = ZoneInfo(TIMEZONE)
    now = datetime.now(UTC)
    today = now.astimezone(tz).date()
    month_start = today.replace(day=1)

    user = User(
        email=f"demo-{uuid.uuid4().hex[:12]}@demo.fivo.app",
        # Nobody signs in with this; the demo hands out tokens directly.
        password_hash=UNUSABLE_PASSWORD_HASH,
        first_name="Guest",
        last_name="Demo",
        preferred_currency="INR",
        timezone=TIMEZONE,
        timezone_set=True,
        onboarded_at=now,
        is_demo=True,
        # Show the opt-ins a judge would try: budgets by voice, call stats.
        call_budget_edits=True,
        call_stats_enabled=True,
    )
    session.add(user)
    await session.flush()

    categories = {
        c.name: c.id
        for c in (
            await session.execute(select(Category).where(Category.user_id.is_(None)))
        ).scalars()
    }
    account = Account(
        user_id=user.id,
        name="Cash & UPI",
        account_type="wallet",
        currency="INR",
        balance=OPENING_BALANCE,
        is_primary=True,
        is_active=True,
    )
    session.add(account)
    await session.flush()

    calls: list[VoiceCall] = []
    for days_ago, duration, transcript in _CALLS:
        day = today - timedelta(days=days_ago)
        call = VoiceCall(
            user_id=user.id,
            trigger="scheduled",
            call_date=day,
            language="en",
            status="completed",
            duration_seconds=duration,
            transcript=transcript.format(name=user.first_name),
        )
        session.add(call)
        calls.append(call)
    await session.flush()
    for call, (days_ago, _, _) in zip(calls, _CALLS, strict=True):
        # created_at drives the Calls list's "Thu 23 Oct, 9:04 pm".
        call.created_at = _at(today - timedelta(days=days_ago), "21:04", tz)
    # One evening nobody picked up, so the call stats aren't a perfect 100%.
    missed = VoiceCall(
        user_id=user.id,
        trigger="scheduled",
        call_date=today - timedelta(days=_MISSED_DAYS_AGO),
        language="en",
        status="no-answer",
    )
    session.add(missed)
    await session.flush()
    missed.created_at = _at(today - timedelta(days=_MISSED_DAYS_AGO), "21:00", tz)

    netflix = RecurringTransaction(
        user_id=user.id,
        account_id=account.id,
        category_id=categories.get("Subscriptions"),
        merchant_name="Netflix",
        amount=Decimal("649"),
        transaction_type="expense",
        payment_method="card",
        frequency="monthly",
        interval=1,
        start_date=month_start,
        next_run_date=(month_start + timedelta(days=32)).replace(day=1),
        last_run_date=month_start,
        is_active=True,
    )
    session.add(netflix)
    await session.flush()

    balance = OPENING_BALANCE

    def add(
        when: datetime,
        merchant: str,
        category: str,
        amount: Decimal,
        method: str,
        *,
        kind: str = "expense",
        call: VoiceCall | None = None,
        recurring: RecurringTransaction | None = None,
    ) -> None:
        nonlocal balance
        session.add(
            Transaction(
                user_id=user.id,
                account_id=account.id,
                category_id=categories.get(category),
                merchant_name=merchant,
                amount=amount,
                transaction_type=kind,
                payment_method=method,
                status="completed",
                occurred_at=when,
                voice_call_id=call.id if call else None,
                recurring_transaction_id=recurring.id if recurring else None,
            )
        )
        balance += amount if kind == "income" else -amount

    add(_at(month_start, "09:00", tz), "Salary", "Income", SALARY, "bank_transfer", kind="income")
    add(_at(month_start, "10:00", tz), "Rent", "Housing", Decimal("15000"), "bank_transfer")
    add(
        _at(month_start, "07:30", tz),
        "Netflix",
        "Subscriptions",
        Decimal("649"),
        "card",
        recurring=netflix,
    )
    planned = [(_at(today - timedelta(days=s.days_ago), s.at, tz), s) for s in _SPENDS]
    # A visitor at 9 am mustn't see a 9:15 metro "just now": today's spends
    # that haven't happened yet move to just before now, in their order.
    ahead = [s for when, s in planned if when > now]
    for when, spend in planned:
        if when > now:
            when = now - timedelta(minutes=20 * (len(ahead) - ahead.index(spend)))
        add(
            when,
            spend.merchant,
            spend.category,
            Decimal(spend.amount),
            spend.method,
            call=calls[spend.call] if spend.call is not None else None,
        )
    account.balance = balance

    review_day = today - timedelta(days=_REVIEW_DAYS_AGO)
    review = VoiceCall(
        user_id=user.id,
        trigger="scheduled",
        kind="review",
        call_date=review_day,
        language="en",
        status="completed",
        duration_seconds=98,
        transcript=_REVIEW.format(name=user.first_name),
    )
    session.add(review)
    await session.flush()
    review.created_at = _at(review_day, "19:02", tz)
    session.add(
        WeeklyGoal(
            user_id=user.id,
            category_id=categories.get(_GOAL_CATEGORY),
            amount=_GOAL_AMOUNT,
            start_date=review_day + timedelta(days=1),
            end_date=review_day + timedelta(days=7),
            call_id=review.id,
        )
    )

    for category, amount in ((None, MONTHLY_BUDGET), ("Food & Dining", FOOD_BUDGET)):
        session.add(
            Budget(
                user_id=user.id,
                category_id=categories.get(category) if category else None,
                amount=amount,
                period="monthly",
                start_date=month_start,
                is_active=True,
            )
        )

    # A monthly bike-loan EMI due tomorrow (paid the last two months on
    # time) and a credit card bill later this week.
    emi = Loan(
        user_id=user.id,
        kind="loan",
        name="Bike loan",
        lender_name="Shakti Finance",
        amount_due=Decimal("3200"),
        frequency="monthly",
        next_due_date=today + timedelta(days=1),
        outstanding=Decimal("38400"),
        installments_left=12,
        remind=True,
    )
    card = Loan(
        user_id=user.id,
        kind="credit_card",
        name="Shakti Platinum card",
        lender_name="Shakti Bank",
        amount_due=Decimal("8400"),
        min_due=Decimal("420"),
        frequency="monthly",
        next_due_date=today + timedelta(days=5),
    )
    session.add_all([emi, card])
    await session.flush()
    # Last month's reminder call: said they'd pay in the morning, then did.
    last_due = emi.next_due_date - relativedelta(months=1)
    reminder = VoiceCall(
        user_id=user.id,
        trigger="scheduled",
        kind="reminder",
        call_date=last_due - timedelta(days=1),
        language="en",
        status="completed",
        duration_seconds=31,
        transcript=_REMINDER.format(name=user.first_name),
    )
    session.add(reminder)
    await session.flush()
    reminder.created_at = _at(last_due - timedelta(days=1), "19:00", tz)
    session.add(
        LoanPromise(
            loan_id=emi.id,
            user_id=user.id,
            due_date=last_due,
            intent="will_pay",
            pay_by=last_due,
            voice_call_id=reminder.id,
        )
    )
    for months_ago in (1, 2):
        due = emi.next_due_date - relativedelta(months=months_ago)
        session.add(
            LoanPayment(
                loan_id=emi.id,
                user_id=user.id,
                due_date=due,
                amount=Decimal("3200"),
                paid_on=due,
                source="call" if months_ago == 1 else "app",
            )
        )

    # The demo branch asks to see this account's weekly totals (Settings).
    if settings.lender_demo_enabled:
        await lender_service.link_demo_guest(session, user)

    await session.flush()
    await session.refresh(user)
    return auth_service._build_token_response(user)  # noqa: SLF001 — same token shape as login


async def check_web_call(session: AsyncSession, user: User) -> None:
    """A demo account gets a few web calls, and all demo accounts share a
    daily pool, so a public demo can't run up Bolna minutes."""
    used = await session.scalar(
        select(func.count())
        .select_from(VoiceCall)
        .where(
            VoiceCall.user_id == user.id, VoiceCall.trigger == "web", VoiceCall.status != "error"
        )
    )
    if (used or 0) >= settings.demo_web_calls_per_account:
        raise AppException(
            status_code=429,
            code="DEMO_CALLS_USED",
            message=(
                f"The demo includes {settings.demo_web_calls_per_account} calls with Fivo, "
                "and you've used them. Sign up to keep talking."
            ),
        )
    day_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    today_total = await session.scalar(
        select(func.count())
        .select_from(VoiceCall)
        .join(User, User.id == VoiceCall.user_id)
        .where(
            User.is_demo.is_(True), VoiceCall.trigger == "web", VoiceCall.created_at >= day_start
        )
    )
    if (today_total or 0) >= settings.demo_web_calls_per_day:
        raise AppException(
            status_code=429,
            code="DEMO_CALLS_BUSY",
            message="Fivo has taken all its demo calls for today. Try again tomorrow.",
        )
