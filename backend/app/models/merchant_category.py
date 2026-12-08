import uuid

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, generate_uuid


class MerchantCategory(TimestampMixin, Base):
    """Where a user wants one merchant's transactions filed from now on
    ("put Swiggy under Food"). A new transaction with no category of its
    own takes it."""

    __tablename__ = "merchant_categories"
    __table_args__ = (
        UniqueConstraint("user_id", "merchant_key", name="uq_merchant_categories_user_merchant"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=generate_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # The merchant's name as matched: lower case, single spaces.
    merchant_key: Mapped[str] = mapped_column(String(200), nullable=False)
    # ...and as the user wrote it, for showing back.
    merchant_name: Mapped[str] = mapped_column(String(200), nullable=False)
    category_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("categories.id", ondelete="CASCADE"), nullable=False
    )
