import uuid
from datetime import date

from sqlalchemy import (
    Date,
    ForeignKey,
    Index,
    Numeric,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, generate_uuid


class TransactionAllocation(TimestampMixin, Base):
    """A slice of a transaction's amount allocated to a specific period.

    Lets a user spread a one-time spend (e.g. a vacation) across multiple
    months for budget/analytics purposes, while the underlying transaction
    keeps its actual date + amount + balance impact untouched. Analytics
    queries that need monthly views use these rows in place of the source
    transaction's amount.
    """

    __tablename__ = "transaction_allocations"
    __table_args__ = (
        # One allocation per (transaction, period) — replace-style edits
        # rely on this to prevent dupes.
        UniqueConstraint(
            "transaction_id", "period_start",
            name="uq_alloc_txn_period",
        ),
        Index("idx_alloc_period_start", "period_start"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=generate_uuid
    )
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # First and last calendar day of the period this slice covers. For the
    # v1 (monthly-only) feature both are normalized to month boundaries.
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(15, 2), nullable=False)

    transaction = relationship("Transaction", back_populates="allocations")
