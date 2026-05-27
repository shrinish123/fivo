import uuid

from sqlalchemy import ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, generate_uuid


class VoiceRecord(TimestampMixin, Base):
    __tablename__ = "voice_records"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=generate_uuid
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    audio_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(
        Numeric(3, 2), nullable=True
    )
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parsed_intent: Mapped[str | None] = mapped_column(
        String(30), nullable=True
    )  # add_transaction | query_balance | ask_advice | set_reminder
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(15), nullable=False, default="pending"
    )  # pending | transcribing | processed | error

    # Relationships
    user = relationship("User", back_populates="voice_records")
    transaction = relationship("Transaction", lazy="selectin")
