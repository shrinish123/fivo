import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, generate_uuid


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=generate_uuid
    )
    email: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    tier: Mapped[str] = mapped_column(
        String(30), nullable=False, default="free"
    )
    preferred_currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="INR"
    )
    timezone: Mapped[str] = mapped_column(
        String(50), nullable=False, default="UTC"
    )
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    onboarded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    accounts = relationship("Account", back_populates="user", lazy="selectin")
    transactions = relationship("Transaction", back_populates="user", lazy="noload")
    budgets = relationship("Budget", back_populates="user", lazy="noload")
    categories = relationship("Category", back_populates="user", lazy="noload")
    chat_sessions = relationship("ChatSession", back_populates="user", lazy="noload")
    insights = relationship("Insight", back_populates="user", lazy="noload")
    voice_records = relationship("VoiceRecord", back_populates="user", lazy="noload")

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"
