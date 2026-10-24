"""Loans, EMIs and credit cards: the next installment, paying it, and what
a call should say about upcoming dues."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal

from dateutil.relativedelta import relativedelta
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.models.category import Category
from app.models.loan import Loan, LoanPayment, LoanPromise
from app.models.user import User
from app.models.voice_call import VoiceCall
from app.schemas.loan import (
    LoanCreate,
    LoanPay,
    LoanPaymentResponse,
    LoanPromiseResponse,
    LoanResponse,
    LoanStatus,
    LoanUpdate,
)
from app.schemas.transaction import PaymentMethod, TransactionCreate, TransactionType
from app.services import transaction_service
from app.services.recurring_service import _pick_default_account
from app.services.voice_call_service import CallToolError, local_now, user_tz

# "Due soon" — what the Home card and calls bring up.
DUE_SOON_DAYS = 3
CATEGORY_NAME = "Loans & EMIs"


def advance(d: date, frequency: str) -> date:
    if frequency == "weekly":
        return d + timedelta(days=7)
    if frequency == "fortnightly":
        return d + timedelta(days=14)
    return d + relativedelta(months=1)


def status_of(loan: Loan, today: date) -> tuple[LoanStatus, int]:
    days = (loan.next_due_date - today).days
    if not loan.is_active:
        return "closed", days
    if days < 0:
        return "overdue", days
    if days == 0:
        return "due_today", days
    if days <= DUE_SOON_DAYS:
        return "due_soon", days
    return "upcoming", days


async def _last_payment(session: AsyncSession, loan_id: uuid.UUID) -> LoanPayment | None:
    return (
        await session.execute(
            select(LoanPayment)
            .where(LoanPayment.loan_id == loan_id)
            .order_by(desc(LoanPayment.paid_on), desc(LoanPayment.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()


async def current_promise(session: AsyncSession, loan: Loan) -> LoanPromise | None:
    """The latest promise about the installment now due."""
    return (
        await session.execute(
            select(LoanPromise)
            .where(LoanPromise.loan_id == loan.id, LoanPromise.due_date == loan.next_due_date)
            .order_by(desc(LoanPromise.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()


async def to_response(session: AsyncSession, loan: Loan, today: date) -> LoanResponse:
    status, days = status_of(loan, today)
    last = await _last_payment(session, loan.id)
    promise = await current_promise(session, loan) if loan.is_active else None
    return LoanResponse.model_validate(
        {
            **{c.name: getattr(loan, c.name) for c in Loan.__table__.columns},
            "status": status,
            "days_until_due": days,
            "last_payment": LoanPaymentResponse.model_validate(last) if last else None,
            "promise": LoanPromiseResponse.model_validate(promise) if promise else None,
        }
    )


async def active_loans(session: AsyncSession, user_id: uuid.UUID) -> list[Loan]:
    return list(
        (
            await session.execute(
                select(Loan)
                .where(Loan.user_id == user_id, Loan.is_active.is_(True))
                .order_by(Loan.next_due_date, Loan.name)
            )
        ).scalars()
    )


async def list_loans(session: AsyncSession, user: User) -> list[LoanResponse]:
    today = local_now(user).date()
    loans = (
        await session.execute(
            select(Loan)
            .where(Loan.user_id == user.id)
            .order_by(desc(Loan.is_active), Loan.next_due_date, Loan.name)
        )
    ).scalars()
    return [await to_response(session, loan, today) for loan in loans]


async def get_loan(session: AsyncSession, user_id: uuid.UUID, loan_id: uuid.UUID) -> Loan:
    loan = await session.get(Loan, loan_id)
    if loan is None or loan.user_id != user_id:
        raise NotFoundError("Loan", str(loan_id))
    return loan


async def create_loan(session: AsyncSession, user: User, data: LoanCreate) -> LoanResponse:
    if data.kind == "loan" and data.min_due is not None:
        raise ValidationError("min_due is for credit cards")
    loan = Loan(user_id=user.id, **data.model_dump())
    session.add(loan)
    await session.flush()
    await session.refresh(loan)
    return await to_response(session, loan, local_now(user).date())


async def update_loan(
    session: AsyncSession, user: User, loan_id: uuid.UUID, data: LoanUpdate
) -> LoanResponse:
    loan = await get_loan(session, user.id, loan_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(loan, field, value)
    await session.flush()
    await session.refresh(loan)
    return await to_response(session, loan, local_now(user).date())


async def delete_loan(session: AsyncSession, user: User, loan_id: uuid.UUID) -> None:
    await session.delete(await get_loan(session, user.id, loan_id))
    await session.flush()


async def _category_id(session: AsyncSession) -> uuid.UUID | None:
    return (
        await session.execute(
            select(Category.id).where(Category.user_id.is_(None), Category.name == CATEGORY_NAME)
        )
    ).scalar_one_or_none()


async def pay(
    session: AsyncSession,
    user: User,
    loan_id: uuid.UUID,
    data: LoanPay,
    *,
    source: Literal["app", "call"] = "app",
    voice_call_id: uuid.UUID | None = None,
) -> LoanResponse:
    """Pay the next installment: record it, post the expense, move the due
    date on. Paying the same installment twice is a conflict."""
    loan = await get_loan(session, user.id, loan_id)
    if not loan.is_active:
        raise ValidationError(f"{loan.name} is closed")
    today = local_now(user).date()
    amount = data.amount or loan.amount_due
    paid_on = data.paid_on or today

    account = await _pick_default_account(session, user.id)
    txn_id = None
    if account is not None:
        occurred = (
            datetime.now(UTC)
            if paid_on == today
            else datetime.combine(paid_on, time(12, 0), tzinfo=user_tz(user))
        )
        txn = await transaction_service.create_transaction(
            session,
            user.id,
            TransactionCreate(
                account_id=account.id,
                merchant_name=f"{loan.name} {_what(loan)}",
                category_id=await _category_id(session),
                amount=amount,
                transaction_type=TransactionType.EXPENSE,
                payment_method=PaymentMethod.BANK_TRANSFER,
                description=loan.lender_name,
                occurred_at=occurred,
            ),
        )
        txn_id = txn.id

    payment = LoanPayment(
        loan_id=loan.id,
        user_id=user.id,
        due_date=loan.next_due_date,
        amount=amount,
        paid_on=paid_on,
        source=source,
        transaction_id=txn_id,
        voice_call_id=voice_call_id,
    )
    try:
        async with session.begin_nested():
            session.add(payment)
            await session.flush()
    except IntegrityError as exc:
        raise ConflictError(f"The {loan.next_due_date} installment is already paid") from exc

    loan.next_due_date = advance(loan.next_due_date, loan.frequency)
    if loan.outstanding is not None:
        loan.outstanding = max(Decimal(0), loan.outstanding - amount)
    if loan.installments_left is not None:
        loan.installments_left -= 1
        if loan.installments_left <= 0:
            loan.is_active = False
    if loan.outstanding == 0:
        loan.is_active = False
    await session.flush()
    await session.refresh(loan)
    return await to_response(session, loan, today)


def _what(loan: Loan) -> str:
    return "card payment" if loan.kind == "credit_card" else "EMI"


def _money(amount: Decimal) -> str:
    return f"₹{amount:,.0f}"


def _when(days: int) -> str:
    if days < 0:
        return f"overdue by {-days} day{'s' if days != -1 else ''}"
    if days == 0:
        return "due today"
    if days == 1:
        return "due tomorrow"
    return f"due in {days} days"


async def dues_line(session: AsyncSession, user: User) -> str | None:
    """Overdue and soon-due installments, numbered for the pay tool, for
    the call's context. None when nothing is close."""
    today = local_now(user).date()
    items = []
    for i, loan in enumerate(await active_loans(session, user.id), start=1):
        _, days = status_of(loan, today)
        if days > DUE_SOON_DAYS:
            continue
        what = "card bill" if loan.kind == "credit_card" else "EMI"
        line = f"[{i}] {loan.name} {what} {_money(loan.amount_due)} {_when(days)}"
        if loan.min_due is not None:
            line += f" (minimum {_money(loan.min_due)})"
        items.append(line)
    return ("Loan and card dues: " + "; ".join(items) + ".") if items else None


async def loan_by_number(session: AsyncSession, user: User, number: int) -> Loan:
    """The loan numbered [n] in dues_line (active loans by due date)."""
    loans = await active_loans(session, user.id)
    if not 1 <= number <= len(loans):
        raise NotFoundError("Loan", f"#{number}")
    return loans[number - 1]


async def pay_by_voice(
    session: AsyncSession, call: VoiceCall, user: User, number: int, amount: float | None
) -> dict[str, object]:
    """mark_due_paid: the agent read the due back and the user said yes."""
    try:
        loan = await loan_by_number(session, user, number)
        name = loan.name
        paid = await pay(
            session,
            user,
            loan.id,
            LoanPay(amount=Decimal(str(amount)) if amount else None),
            source="call",
            voice_call_id=call.id,
        )
    except NotFoundError as exc:
        raise CallToolError(f"There's no due numbered {number}") from exc
    except (ConflictError, ValidationError) as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
        raise CallToolError(str(detail["message"])) from exc
    last = paid.last_payment
    summary = f"Marked {name} paid: {_money(last.amount if last else Decimal(0))}."
    if paid.is_active:
        summary += f" Next due {paid.next_due_date.strftime('%d %B')}."
    else:
        summary += " That was the last one — it's closed."
    return {"ok": True, "summary": summary}


PromiseIntent = Literal["will_pay", "partial", "cannot"]


async def record_promise(
    session: AsyncSession,
    call: VoiceCall,
    user: User,
    number: int,
    intent: PromiseIntent,
    amount: float | None,
    pay_by: str | None,
    reason: str | None,
) -> dict[str, object]:
    """record_promise: what they said they'll do about a due on a call."""
    try:
        loan = await loan_by_number(session, user, number)
    except NotFoundError as exc:
        raise CallToolError(f"There's no due numbered {number}") from exc
    today = local_now(user).date()
    by: date | None = None
    if pay_by:
        key = pay_by.strip().lower()
        if key == "today":
            by = today
        elif key == "tomorrow":
            by = today + timedelta(days=1)
        else:
            try:
                by = date.fromisoformat(key)
            except ValueError:
                by = None
    if intent == "partial" and not amount:
        raise CallToolError("A partial payment needs the amount")
    session.add(
        LoanPromise(
            loan_id=loan.id,
            user_id=user.id,
            due_date=loan.next_due_date,
            intent=intent,
            amount=Decimal(str(amount)) if amount else None,
            pay_by=by,
            reason=(reason or "").strip()[:300] or None,
            voice_call_id=call.id,
        )
    )
    await session.flush()
    what = f"{loan.name} {_what(loan)}"
    if intent == "will_pay":
        when = f" by {by.strftime('%d %B')}" if by else " on time"
        summary = f"Noted: you'll pay the {what}{when}."
    elif intent == "partial":
        summary = f"Noted: you'll pay {_money(Decimal(str(amount)))} of the {what} for now."
    else:
        summary = f"Noted that the {what} will be hard this time."
    return {"ok": True, "summary": summary}


async def reminder_context(session: AsyncSession, user: User) -> tuple[str, str, str]:
    """(summary, Hindi opener, English opener) for a reminder call: the dues
    line, and an opener naming the nearest due."""
    today = local_now(user).date()
    loans = [
        loan
        for loan in await active_loans(session, user.id)
        if status_of(loan, today)[1] <= DUE_SOON_DAYS
    ]
    summary = await dues_line(session, user) or "No loan or card dues in the next three days."
    if not loans:
        return summary, "", ""
    first = loans[0]
    _, days = status_of(first, today)
    amount = _money(first.amount_due)
    en = (
        f"Quick reminder — your {first.name} {_what(first)} of {amount} is {_when(days)}. "
        "Will you be able to pay it?"
    )
    hi_when = (
        "कल है"
        if days == 1
        else "आज है"
        if days == 0
        else f"{-days} दिन से बाकी है"
        if days < 0
        else f"{days} दिन में है"
    )
    hi = f"एक छोटी सी याद — आपकी {first.name} की {amount} की EMI {hi_when}। भर पाएँगे?"
    return summary, hi, en
