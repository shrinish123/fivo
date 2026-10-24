import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, generate_uuid


class Transaction(TimestampMixin, Base):
    __tablename__ = "transactions"
    __table_args__ = (
        Index("idx_txn_user_date", "user_id", "occurred_at"),
        Index("idx_txn_user_category", "user_id", "category_id"),
        Index("idx_txn_user_type", "user_id", "transaction_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=generate_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )
    merchant_name: Mapped[str] = mapped_column(String(200), nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(15, 2), nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(10), nullable=False)  # income | expense
    payment_method: Mapped[str] = mapped_column(
        String(20), nullable=False, default="card"
    )  # upi | card | bank_transfer | cash | wallet
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(15), nullable=False, default="completed"
    )  # completed | pending | failed | cancelled
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[list[str] | None] = mapped_column(ARRAY(String), nullable=True, default=list)
    receipt_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # NULL = manual entry (or pre-recurring-feature row). Non-NULL = this
    # transaction was materialized from the referenced recurring rule.
    recurring_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("recurring_transactions.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Non-NULL = saved during this Bolna phone call (confirm_staged).
    voice_call_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("voice_calls.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Relationships
    user = relationship("User", back_populates="transactions")
    account = relationship("Account", back_populates="transactions")
    category = relationship("Category", back_populates="transactions", lazy="selectin")
    allocations = relationship(
        "TransactionAllocation",
        back_populates="transaction",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="TransactionAllocation.period_start",
    )
