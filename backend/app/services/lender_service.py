"""The lender's early-warning board: borrowers who share with a lender,
their weekly money in/out, check-ins, dues, and plain-language flags.

Lenders only ever see aggregates — weekly totals, check-in days, dues and
what the borrower said about them — never individual transactions, and
only for borrowers whose link is active (they consented).
"""

from __future__ import annotations

import random
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import Date, case, cast, delete, func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.security import hash_password
from app.models.account import Account
from app.models.category import Category
from app.models.lender import BorrowerLink, Lender
from app.models.loan import Loan, LoanPayment, LoanPromise
from app.models.transaction import Transaction
from app.models.user import User
from app.models.voice_call import VoiceCall
from app.services import loan_service, streak_service
from app.services.voice_call_service import _local_day_bounds, local_now

Severity = Literal["high", "medium", "info"]

# RBI caps a microfinance borrower's total repayments at 50% of household income.
EMI_INCOME_CAP = 0.5
INCOME_DROP = 0.3
MISSED_CHECKINS = 3
WEEKS_SHOWN = 8
_MONTHLY_FACTOR = {"weekly": 52 / 12, "fortnightly": 26 / 12, "monthly": 1.0}


@dataclass
class Flag:
    code: str
    label: str
    severity: Severity

    @property
    def weight(self) -> int:
        return {"high": 4, "medium": 2, "info": 0}[self.severity]


def _money(amount: float) -> str:
    return f"₹{amount:,.0f}"


async def _flows(
    session: AsyncSession, user: User, first: date, last: date
) -> tuple[float, float]:
    """(income, expense) over local days first..last inclusive."""
    start, _ = _local_day_bounds(user, first)
    _, end = _local_day_bounds(user, last)
    rows = await session.execute(
        select(Transaction.transaction_type, func.coalesce(func.sum(Transaction.amount), 0))
        .where(
            Transaction.user_id == user.id,
            Transaction.occurred_at >= start,
            Transaction.occurred_at < end,
        )
        .group_by(Transaction.transaction_type)
    )
    totals = {kind: float(amount) for kind, amount in rows.all()}
    return totals.get("income", 0.0), totals.get("expense", 0.0)


def monthly_obligation(loans: list[Loan]) -> float:
    """EMIs (and card minimums) per month."""
    total = 0.0
    for loan in loans:
        amount = loan.min_due if loan.kind == "credit_card" and loan.min_due else loan.amount_due
        total += float(amount) * _MONTHLY_FACTOR.get(loan.frequency, 1.0)
    return total


_FLOW_KEYS = ("in7", "out7", "in14", "out14", "in_prior28", "in30")


def _local_day(column: Any) -> Any:
    """A timestamptz column as the user's local date (needs users joined)."""
    return cast(func.timezone(func.coalesce(User.timezone, "UTC"), column), Date)


async def _batch_flows(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, float]]:
    """Money in/out per borrower over the windows the flags use, in each
    borrower's own timezone — one query for everyone."""
    day = _local_day(Transaction.occurred_at)
    today = _local_day(func.now())
    income = Transaction.transaction_type == "income"
    expense = Transaction.transaction_type == "expense"

    def total(cond: Any) -> Any:
        return func.coalesce(func.sum(case((cond, Transaction.amount), else_=0)), 0)

    rows = await session.execute(
        select(
            Transaction.user_id,
            total(income & (day > today - 7)),
            total(expense & (day > today - 7)),
            total(income & (day > today - 14)),
            total(expense & (day > today - 14)),
            total(income & (day > today - 42) & (day <= today - 14)),
            total(income & (day > today - 30)),
        )
        .join(User, User.id == Transaction.user_id)
        .where(
            Transaction.user_id.in_(ids),
            Transaction.occurred_at >= datetime.now(UTC) - timedelta(days=44),
            day <= today,
        )
        .group_by(Transaction.user_id)
    )
    return {row[0]: dict(zip(_FLOW_KEYS, map(float, row[1:]), strict=True)) for row in rows.all()}


async def _batch_logged(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, set[date]]:
    """Days each borrower logged something or finished a daily call (the
    streak rule), over the last ~two weeks."""
    since = datetime.now(UTC) - timedelta(days=16)
    day = _local_day(Transaction.occurred_at)
    logged: dict[uuid.UUID, set[date]] = {i: set() for i in ids}
    txn_days = await session.execute(
        select(Transaction.user_id, day)
        .join(User, User.id == Transaction.user_id)
        .where(Transaction.user_id.in_(ids), Transaction.occurred_at >= since)
        .distinct()
    )
    call_days = await session.execute(
        select(VoiceCall.user_id, VoiceCall.call_date)
        .where(
            VoiceCall.user_id.in_(ids),
            VoiceCall.kind == "daily",
            VoiceCall.status == "completed",
            VoiceCall.call_date >= since.date(),
        )
        .distinct()
    )
    for user_id, d in [*txn_days.all(), *call_days.all()]:
        logged[user_id].add(d)
    return logged


async def snapshots(session: AsyncSession, users: list[User]) -> list[dict[str, Any]]:
    """Everything the board shows about each borrower, plus their flags.
    A fixed handful of queries however many borrowers there are."""
    if not users:
        return []
    ids = [u.id for u in users]
    flows = await _batch_flows(session, ids)
    logged = await _batch_logged(session, ids)
    loans = list(
        (
            await session.execute(
                select(Loan)
                .where(Loan.user_id.in_(ids), Loan.is_active.is_(True))
                .order_by(Loan.next_due_date, Loan.name)
            )
        ).scalars()
    )
    promises: dict[tuple[uuid.UUID, date], LoanPromise] = {}
    if loans:
        for p in (
            await session.execute(
                select(LoanPromise)
                .where(LoanPromise.loan_id.in_([loan.id for loan in loans]))
                .order_by(LoanPromise.created_at.desc())
            )
        ).scalars():
            promises.setdefault((p.loan_id, p.due_date), p)
    by_user: dict[uuid.UUID, list[Loan]] = {i: [] for i in ids}
    for loan in loans:
        by_user[loan.user_id].append(loan)
    empty = dict.fromkeys(_FLOW_KEYS, 0.0)
    return [
        _build(u, flows.get(u.id, empty), logged[u.id], by_user[u.id], promises) for u in users
    ]


async def snapshot(session: AsyncSession, user: User) -> dict[str, Any]:
    return (await snapshots(session, [user]))[0]


def _build(
    user: User,
    f: dict[str, float],
    logged: set[date],
    loans: list[Loan],
    promises: dict[tuple[uuid.UUID, date], LoanPromise],
) -> dict[str, Any]:
    today = local_now(user).date()
    joined = local_now(user, user.created_at).date() if user.created_at else None
    logged = {d for d in logged if d >= today - timedelta(days=13)}
    # The last seven finished days: today isn't over yet.
    expected = [
        d
        for d in (today - timedelta(days=i) for i in range(7, 0, -1))
        if not streak_service.is_off_day(user, d) and not (joined and d < joined)
    ]
    checked = [d for d in expected if d in logged]
    last_checkin = max(logged) if logged else None

    dues: list[dict[str, Any]] = []
    for loan in loans:
        status, days = loan_service.status_of(loan, today)
        promise = promises.get((loan.id, loan.next_due_date))
        dues.append(
            {
                "name": loan.name,
                "kind": loan.kind,
                "amount_due": float(loan.amount_due),
                "frequency": loan.frequency,
                "next_due_date": loan.next_due_date,
                "status": status,
                "days_until_due": days,
                "promise": (
                    {
                        "intent": promise.intent,
                        "amount": float(promise.amount) if promise.amount else None,
                        "pay_by": promise.pay_by,
                        "reason": promise.reason,
                    }
                    if promise
                    else None
                ),
            }
        )
    in14, out14, in30 = f["in14"], f["out14"], f["in30"]
    emi_month = monthly_obligation(loans)
    emi_ratio = emi_month / in30 if in30 > 0 else None

    flags: list[Flag] = []
    for due in dues:
        if due["status"] == "overdue":
            n = -due["days_until_due"]
            flags.append(Flag("overdue", f"EMI overdue {n} day{'s' if n != 1 else ''}", "high"))
        said: dict[str, Any] | None = due["promise"]
        if said and said["intent"] == "cannot":
            why = f": {said['reason']}" if said["reason"] else ""
            flags.append(Flag("cannot_pay", f"Said can't pay this time{why}", "high"))
        elif said and said["intent"] == "partial":
            flags.append(
                Flag("partial", f"Can pay {_money(said['amount'] or 0)} for now", "medium")
            )
    if emi_ratio is not None and emi_ratio > EMI_INCOME_CAP:
        flags.append(Flag("emi_ratio", f"EMIs {emi_ratio:.0%} of income", "high"))
    elif emi_month > 0 and in30 == 0:
        flags.append(Flag("no_income", "No income logged in 30 days", "medium"))
    if out14 > in14 > 0 or (in14 == 0 and out14 > 0):
        flags.append(Flag("spend_gt_income", "Spending more than income (2 weeks)", "medium"))
    baseline = f["in_prior28"] / 2
    if baseline > 0 and in14 < baseline * (1 - INCOME_DROP):
        flags.append(Flag("income_drop", f"Income down {1 - in14 / baseline:.0%}", "medium"))
    missed = len(expected) - len(checked)
    if missed >= MISSED_CHECKINS:
        flags.append(Flag("missed_checkins", f"Missed {missed} check-ins this week", "medium"))

    return {
        "user_id": user.id,
        "name": f"{user.first_name} {user.last_name[:1]}.".strip(),
        "income_week": f["in7"],
        "spend_week": f["out7"],
        "checkins": len(checked),
        "checkins_expected": len(expected),
        "last_checkin": last_checkin,
        "emi_month": round(emi_month),
        "emi_ratio": round(emi_ratio, 2) if emi_ratio is not None else None,
        "dues": dues,
        "flags": [fl.__dict__ for fl in flags],
        "risk": sum(fl.weight for fl in flags),
    }


async def _staff_lender(session: AsyncSession, staff: User) -> Lender:
    if staff.lender_id is None:
        raise ForbiddenError("Only a lender's staff can see the lender view")
    lender = await session.get(Lender, staff.lender_id)
    if lender is None:
        raise ForbiddenError("Only a lender's staff can see the lender view")
    return lender


async def _borrowers(session: AsyncSession, lender: Lender) -> list[User]:
    return list(
        (
            await session.execute(
                select(User)
                .join(BorrowerLink, BorrowerLink.user_id == User.id)
                .where(BorrowerLink.lender_id == lender.id, BorrowerLink.status == "active")
                .order_by(User.first_name)
            )
        ).scalars()
    )


async def portfolio(session: AsyncSession, staff: User) -> dict[str, Any]:
    lender = await _staff_lender(session, staff)
    if lender.is_demo:
        await ensure_demo_lender(session)
    rows = await snapshots(session, await _borrowers(session, lender))
    rows.sort(key=lambda r: (-r["risk"], r["name"]))
    invited = await session.scalar(
        select(func.count())
        .select_from(BorrowerLink)
        .where(BorrowerLink.lender_id == lender.id, BorrowerLink.status == "invited")
    )
    expected = sum(r["checkins_expected"] for r in rows)
    ratios = [r["emi_ratio"] for r in rows if r["emi_ratio"] is not None]
    return {
        "lender": {"name": lender.name, "branch": lender.branch, "is_demo": lender.is_demo},
        "kpis": {
            "enrolled": len(rows),
            "invited": invited or 0,
            "checkin_rate": round(sum(r["checkins"] for r in rows) / expected, 2)
            if expected
            else None,
            "flagged": sum(1 for r in rows if r["risk"] > 0),
            "avg_emi_ratio": round(sum(ratios) / len(ratios), 2) if ratios else None,
            "due_this_week": round(
                sum(
                    d["amount_due"]
                    for r in rows
                    for d in r["dues"]
                    if d["status"] in ("overdue", "due_today", "due_soon")
                )
            ),
        },
        "borrowers": rows,
    }


async def borrower_detail(
    session: AsyncSession, staff: User, borrower_id: uuid.UUID
) -> dict[str, Any]:
    lender = await _staff_lender(session, staff)
    link = (
        await session.execute(
            select(BorrowerLink).where(
                BorrowerLink.lender_id == lender.id,
                BorrowerLink.user_id == borrower_id,
                BorrowerLink.status == "active",
            )
        )
    ).scalar_one_or_none()
    borrower = await session.get(User, borrower_id) if link else None
    if borrower is None:
        raise NotFoundError("Borrower", str(borrower_id))
    snap = await snapshot(session, borrower)
    today = local_now(borrower).date()
    weeks = []
    for i in range(WEEKS_SHOWN - 1, -1, -1):
        last = today - timedelta(days=7 * i)
        first = last - timedelta(days=6)
        income, spend = await _flows(session, borrower, first, last)
        weeks.append({"start": first, "end": last, "income": income, "spend": spend})
    streak = await streak_service.get_streak(session, borrower)
    payments = (
        await session.execute(
            select(LoanPayment.paid_on, LoanPayment.due_date, LoanPayment.amount, Loan.name)
            .join(Loan, Loan.id == LoanPayment.loan_id)
            .where(LoanPayment.user_id == borrower.id)
            .order_by(LoanPayment.paid_on.desc())
            .limit(8)
        )
    ).all()
    return {
        **snap,
        "consented_at": link.consented_at if link else None,
        "weeks": weeks,
        "checkin_days": streak["days"],
        "payments": [
            {
                "loan": name,
                "amount": float(amount),
                "due_date": due,
                "paid_on": paid,
                "late_days": max(0, (paid - due).days),
            }
            for paid, due, amount, name in payments
        ],
    }


async def invite(session: AsyncSession, staff: User, phone: str) -> dict[str, Any]:
    """Ask a Fivo user (by phone number) to share with this lender."""
    lender = await _staff_lender(session, staff)
    borrower = (
        await session.execute(select(User).where(User.phone_number == phone.strip()))
    ).scalar_one_or_none()
    if borrower is None:
        raise NotFoundError("Fivo user with phone", phone)
    link = (
        await session.execute(
            select(BorrowerLink).where(
                BorrowerLink.lender_id == lender.id, BorrowerLink.user_id == borrower.id
            )
        )
    ).scalar_one_or_none()
    if link is None:
        link = BorrowerLink(lender_id=lender.id, user_id=borrower.id, status="invited")
        session.add(link)
    elif link.status == "revoked":
        link.status = "invited"
    await session.flush()
    return {"status": link.status}


# ---------------------------------------------------------------------------
# Borrower side: who I share with
# ---------------------------------------------------------------------------


async def my_lenders(session: AsyncSession, user: User) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(BorrowerLink, Lender)
        .join(Lender, Lender.id == BorrowerLink.lender_id)
        .where(BorrowerLink.user_id == user.id)
        .order_by(Lender.name)
    )
    return [
        {
            "id": link.id,
            "lender": lender.name,
            "branch": lender.branch,
            "status": link.status,
            "consented_at": link.consented_at,
        }
        for link, lender in rows.all()
    ]


async def set_sharing(
    session: AsyncSession, user: User, link_id: uuid.UUID, share: bool
) -> list[dict[str, Any]]:
    link = await session.get(BorrowerLink, link_id)
    if link is None or link.user_id != user.id:
        raise NotFoundError("Lender link", str(link_id))
    now = datetime.now(UTC)
    if share:
        link.status, link.consented_at, link.revoked_at = "active", now, None
    else:
        link.status, link.revoked_at = "revoked", now
    await session.flush()
    return await my_lenders(session, user)


# ---------------------------------------------------------------------------
# The shared demo branch
# ---------------------------------------------------------------------------

DEMO_LENDER = "Sahyog Microfinance"
DEMO_BRANCH = "Pune · Hadapsar branch"
DEMO_TZ = ZoneInfo("Asia/Kolkata")
DEMO_EMAIL_DOMAIN = "borrowers.demo.fivo.app"

_NAMES = [
    ("Sunita", "Kamble"),
    ("Asha", "Pawar"),
    ("Meena", "Deshmukh"),
    ("Ravi", "More"),
    ("Lata", "Shinde"),
    ("Kavita", "Jadhav"),
    ("Rekha", "Gaikwad"),
    ("Pooja", "Salunkhe"),
    ("Anita", "Bhosale"),
    ("Savita", "Kale"),
    ("Manisha", "Patil"),
    ("Sangeeta", "Kulkarni"),
    ("Jyoti", "Waghmare"),
    ("Vandana", "Chavan"),
    ("Shobha", "Sawant"),
    ("Priya", "Mane"),
    ("Neeta", "Thorat"),
    ("Usha", "Kadam"),
    ("Seema", "Lokhande"),
    ("Ramesh", "Nikam"),
    ("Archana", "Ghule"),
    ("Bharti", "Shelke"),
    ("Suman", "Dhumal"),
    ("Kiran", "Sonawane"),
    ("Alka", "Bhor"),
    ("Shalini", "Gore"),
    ("Mangal", "Kharat"),
    ("Sarika", "Jagtap"),
    ("Deepa", "Wagh"),
    ("Nanda", "Raut"),
    ("Vaishali", "Mohite"),
    ("Ujwala", "Phadke"),
    ("Sushma", "Ingle"),
    ("Kalpana", "Pingle"),
    ("Rupali", "Kokate"),
    ("Geeta", "Ahire"),
    ("Mohan", "Bansode"),
    ("Chhaya", "Londhe"),
    ("Yogita", "Darade"),
    ("Sheetal", "Mhaske"),
]

# How each synthetic borrower behaves, in _NAMES order (first ones get
# the flags so the board leads with them).
_ARCHETYPES = (
    ["overdue_cannot"] * 2
    + ["emi_heavy"] * 2
    + ["spend_up"] * 3
    + ["income_drop"] * 3
    + ["silent"] * 3
    + ["partial"]
    + ["on_track"] * 26
)

_REASONS = ["shop closed for a week, I was unwell", "husband's work stopped, rain"]

_UNUSABLE_HASH: str | None = None


def _unusable_password() -> str:
    """One bcrypt hash of a random secret for every synthetic borrower:
    nobody signs in as them, and hashing 40 apart costs ~10 s."""
    global _UNUSABLE_HASH
    if _UNUSABLE_HASH is None:
        _UNUSABLE_HASH = hash_password(secrets.token_urlsafe(24))
    return _UNUSABLE_HASH


async def _categories(session: AsyncSession) -> dict[str, uuid.UUID]:
    return {
        c.name: c.id
        for c in (
            await session.execute(select(Category).where(Category.user_id.is_(None)))
        ).scalars()
    }


async def ensure_demo_lender(session: AsyncSession) -> Lender:
    """The shared demo branch, with its ~40 synthetic borrowers generated
    for today (regenerated once a day so dates stay current)."""
    await session.execute(text("SELECT pg_advisory_xact_lock(7240531)"))
    lender = (
        await session.execute(select(Lender).where(Lender.is_demo.is_(True)).limit(1))
    ).scalar_one_or_none()
    today = datetime.now(DEMO_TZ).date()
    if lender is None:
        lender = Lender(name=DEMO_LENDER, branch=DEMO_BRANCH, is_demo=True)
        session.add(lender)
        await session.flush()
    if lender.seeded_on == today:
        present = await session.scalar(
            select(func.count()).select_from(User).where(User.email.like(f"%@{DEMO_EMAIL_DOMAIN}"))
        )
        if (present or 0) >= len(_NAMES):
            return lender
    await session.execute(delete(User).where(User.email.like(f"%@{DEMO_EMAIL_DOMAIN}")))
    categories = await _categories(session)
    for i, ((first, last), archetype) in enumerate(zip(_NAMES, _ARCHETYPES, strict=True)):
        await _seed_borrower(session, lender, categories, i, first, last, archetype, today)
    lender.seeded_on = today
    await session.flush()
    return lender


async def _seed_borrower(
    session: AsyncSession,
    lender: Lender,
    categories: dict[str, uuid.UUID],
    i: int,
    first: str,
    last: str,
    archetype: str,
    today: date,
) -> None:
    rng = random.Random(f"{i}-{today.isoformat()}")
    now = datetime.now(UTC)
    user = User(
        email=f"b{i}-{today:%Y%m%d}@{DEMO_EMAIL_DOMAIN}",
        password_hash=_unusable_password(),
        first_name=first,
        last_name=last,
        preferred_currency="INR",
        timezone="Asia/Kolkata",
        onboarded_at=now,
    )
    session.add(user)
    await session.flush()
    user.created_at = now - timedelta(days=70)
    account = Account(
        user_id=user.id, name="Cash", account_type="wallet", currency="INR", is_primary=True
    )
    session.add(account)
    await session.flush()

    daily_income = rng.randrange(500, 1100, 10)
    monthly_income = daily_income * 26
    emi_share = rng.uniform(0.55, 0.65) if archetype == "emi_heavy" else rng.uniform(0.22, 0.38)
    weekly_emi = Decimal(round(monthly_income * emi_share / (52 / 12), -1))

    rows: list[dict[str, Any]] = []
    # Eight weeks shown, plus four before as the income baseline.
    for days_ago in range(83, -1, -1):
        day = today - timedelta(days=days_ago)
        recent = days_ago < 14
        log_p = 0.95 if archetype == "on_track" else 0.9
        if archetype == "silent" and days_ago < 8:
            log_p = 0.2
        if rng.random() > log_p or (days_ago == 0 and rng.random() < 0.5):
            continue
        income = daily_income * rng.uniform(0.8, 1.2)
        if archetype == "income_drop" and recent:
            income *= rng.uniform(0.45, 0.6)
        if archetype == "overdue_cannot" and days_ago < 9:
            income *= 0.3
        spend_share = rng.uniform(0.55, 0.75)
        if archetype == "spend_up" and recent:
            spend_share = rng.uniform(1.25, 1.6)
        spend = income * spend_share
        noon = datetime.combine(day, time(12, 0), tzinfo=DEMO_TZ)
        if rng.random() < 0.95:
            rows.append(
                _txn(
                    user,
                    account,
                    categories.get("Income"),
                    "Daily earnings",
                    income,
                    "income",
                    noon,
                )
            )
        for name, cat, share in (
            ("Groceries", "Food & Dining", 0.5),
            ("Auto / bus", "Transport", 0.15),
            ("Household", "Shopping", 0.35),
        ):
            rows.append(
                _txn(
                    user,
                    account,
                    categories.get(cat),
                    name,
                    spend * share * rng.uniform(0.7, 1.3),
                    "expense",
                    noon + timedelta(hours=rng.randint(1, 8)),
                )
            )
        if archetype == "spend_up" and days_ago in (9, 4):
            rows.append(
                _txn(
                    user,
                    account,
                    categories.get("Health"),
                    "Hospital",
                    daily_income * rng.uniform(4, 7),
                    "expense",
                    noon,
                )
            )
    if rows:
        await session.execute(insert(Transaction), rows)

    overdue = archetype == "overdue_cannot"
    next_due = today - timedelta(days=2) if overdue else today + timedelta(days=rng.randint(0, 6))
    loan = Loan(
        user_id=user.id,
        kind="loan",
        name="Sahyog group loan",
        lender_name=DEMO_LENDER,
        amount_due=weekly_emi,
        frequency="weekly",
        next_due_date=next_due,
        outstanding=weekly_emi * rng.randint(10, 40),
        remind=True,
    )
    session.add(loan)
    await session.flush()
    for week in range(1, 7):
        due = next_due - timedelta(days=7 * week)
        late = rng.choice([0, 0, 0, 1, 2]) if archetype in ("silent", "income_drop") else 0
        session.add(
            LoanPayment(
                loan_id=loan.id,
                user_id=user.id,
                due_date=due,
                amount=weekly_emi,
                paid_on=due + timedelta(days=late),
                source=rng.choice(["call", "call", "app"]),
            )
        )
    if overdue:
        session.add(
            LoanPromise(
                loan_id=loan.id,
                user_id=user.id,
                due_date=next_due,
                intent="cannot",
                reason=_REASONS[i % len(_REASONS)],
            )
        )
    elif archetype == "partial":
        session.add(
            LoanPromise(
                loan_id=loan.id,
                user_id=user.id,
                due_date=next_due,
                intent="partial",
                amount=Decimal(round(float(weekly_emi) * 0.5, -1)),
            )
        )
    session.add(
        BorrowerLink(
            lender_id=lender.id,
            user_id=user.id,
            status="active",
            consented_at=now - timedelta(days=60),
        )
    )


def _txn(
    user: User,
    account: Account,
    category_id: uuid.UUID | None,
    merchant: str,
    amount: float,
    kind: str,
    at: datetime,
) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(),
        "user_id": user.id,
        "account_id": account.id,
        "category_id": category_id,
        "merchant_name": merchant,
        "amount": Decimal(round(amount, -1) or 10),
        "transaction_type": kind,
        "payment_method": "cash",
        "occurred_at": at,
        "status": "completed",
        "tags": [],
    }


async def link_demo_guest(session: AsyncSession, guest: User) -> None:
    """A "Try Fivo" account gets a sharing request from the demo branch, so
    the borrower's side of consent can be tried too."""
    lender = await ensure_demo_lender(session)
    session.add(BorrowerLink(lender_id=lender.id, user_id=guest.id, status="invited"))
    await session.flush()


async def create_demo_staff(session: AsyncSession) -> User:
    """A throwaway loan-officer account on the demo branch (24h, like the
    borrower demo)."""
    lender = await ensure_demo_lender(session)
    staff = User(
        email=f"officer-{uuid.uuid4().hex[:10]}@demo.fivo.app",
        password_hash=hash_password(secrets.token_urlsafe(24)),
        first_name="Priya",
        last_name="Loan officer",
        preferred_currency="INR",
        timezone="Asia/Kolkata",
        onboarded_at=datetime.now(UTC),
        is_demo=True,
        lender_id=lender.id,
    )
    session.add(staff)
    await session.flush()
    return staff


WARM_EVERY_SECONDS = 15 * 60


async def demo_warm_loop() -> None:
    """Keep the demo branch generated for today, so the first visitor of the
    day doesn't wait for 40 borrowers to be made (it takes seconds)."""
    import asyncio
    import logging

    from app.core.database import async_session_factory

    log = logging.getLogger(__name__)
    while True:
        try:
            async with async_session_factory() as session:
                await ensure_demo_lender(session)
                await session.commit()
        except Exception:  # noqa: BLE001 - a bad tick must not kill the loop
            log.exception("demo lender warm-up failed")
        await asyncio.sleep(WARM_EVERY_SECONDS)
