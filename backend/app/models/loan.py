import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, generate_uuid


class Loan(TimestampMixin, Base):
    """A loan or credit card the user is paying off.

    The next installment is ``(next_due_date, amount_due)``. Paying it
    (loan_service.pay) records a LoanPayment, posts an expense, and moves
    ``next_due_date`` one ``frequency`` on. For a credit card ``amount_due``
    is the statement amount and ``min_due`` its minimum. Unlike a recurring
    bill nothing posts by itself: whether an EMI was actually paid is the
    point.
    """

    __tablename__ = "loans"
    __table_args__ = (
        CheckConstraint("kind IN ('loan','credit_card')", name="ck_loans_kind"),
        CheckConstraint(
            "frequency IN ('weekly','fortnightly','monthly')", name="ck_loans_frequency"
        ),
        Index("idx_loans_user_active_due", "user_id", "is_active", "next_due_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=generate_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # loan | credit_card
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    lender_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    amount_due: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    min_due: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    # weekly | fortnightly | monthly (microfinance repays weekly/fortnightly)
    frequency: Mapped[str] = mapped_column(
        String(12), nullable=False, default="monthly", server_default="monthly"
    )
    next_due_date: Mapped[date] = mapped_column(Date, nullable=False)
    outstanding: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    installments_left: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Opt-in reminder call before the due date (call_scheduler).
    remind: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )


class LoanPayment(TimestampMixin, Base):
    """One installment paid, and the expense it posted."""

    __tablename__ = "loan_payments"
    __table_args__ = (
        CheckConstraint("source IN ('app','call')", name="ck_loan_payments_source"),
        UniqueConstraint("loan_id", "due_date", name="uq_loan_payments_installment"),
        Index("idx_loan_payments_user_paid", "user_id", "paid_on"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=generate_uuid)
    loan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("loans.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # The installment paid: the loan's next_due_date when it was paid.
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    # app | call
    source: Mapped[str] = mapped_column(String(8), nullable=False, default="app")
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    voice_call_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("voice_calls.id", ondelete="SET NULL"), nullable=True
    )


class LoanPromise(TimestampMixin, Base):
    """What the borrower said they'd do about an installment, on a call:
    will_pay (by pay_by), partial (amount), or cannot (reason). The latest
    one for the current installment is what the app and lender see."""

    __tablename__ = "loan_promises"
    __table_args__ = (
        CheckConstraint(
            "intent IN ('will_pay','partial','cannot')", name="ck_loan_promises_intent"
        ),
        Index("idx_loan_promises_loan_due", "loan_id", "due_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=generate_uuid)
    loan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("loans.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    # will_pay | partial | cannot
    intent: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    pay_by: Mapped[date | None] = mapped_column(Date, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    voice_call_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("voice_calls.id", ondelete="SET NULL"), nullable=True
    )
