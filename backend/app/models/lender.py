import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, generate_uuid


class Lender(TimestampMixin, Base):
    """An MFI / NBFC branch. Its staff are users with ``lender_id`` set."""

    __tablename__ = "lenders"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=generate_uuid)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    branch: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # The shared "Try the lender view" branch (lender_service.ensure_demo_lender).
    is_demo: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    seeded_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class BorrowerLink(TimestampMixin, Base):
    """A borrower sharing with a lender. invited → active once the borrower
    consents → revoked when they stop. Lenders see weekly totals and flags
    of active links only — never individual transactions."""

    __tablename__ = "borrower_links"
    __table_args__ = (
        CheckConstraint(
            "status IN ('invited','active','revoked')", name="ck_borrower_links_status"
        ),
        UniqueConstraint("lender_id", "user_id", name="uq_borrower_links_pair"),
        Index("idx_borrower_links_lender_status", "lender_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=generate_uuid)
    lender_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("lenders.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # invited | active | revoked
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="invited")
    consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
