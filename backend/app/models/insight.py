import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, generate_uuid


class Insight(TimestampMixin, Base):
    __tablename__ = "insights"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=generate_uuid
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    insight_type: Mapped[str] = mapped_column(
        String(30), nullable=False
    )  # spending_pattern | savings_opportunity | yield_opportunity
    #    | subscription_optimization | budget_alert | trend_analysis
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    impact_value: Mapped[float | None] = mapped_column(
        Numeric(15, 2), nullable=True
    )
    impact_percentage: Mapped[float | None] = mapped_column(
        Numeric(5, 2), nullable=True
    )
    category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    action_type: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )  # cancel_subscription | consolidate | rebalance | reduce_spending
    status: Mapped[str] = mapped_column(
        String(15), nullable=False, default="active"
    )  # active | dismissed | executed
    data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    user = relationship("User", back_populates="insights")
