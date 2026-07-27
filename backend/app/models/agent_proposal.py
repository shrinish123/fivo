import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, generate_uuid


class AgentProposal(TimestampMixin, Base):
    """A pending write the agent has proposed but the user hasn't confirmed.

    Lifecycle:
      proposed → committed   (user clicked Save on the card)
      proposed → cancelled   (user clicked Cancel)
      proposed → expired     (TTL hit; nightly Celery sweep flips status)
    """

    __tablename__ = "agent_proposals"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=generate_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False
    )
    # Nullable: proposal is created mid-planning; the assistant ChatMessage
    # row only lands at done time. agent_service back-fills this once the
    # message id exists.
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="proposed", server_default="proposed"
    )
    # Pointer to the persisted resource after commit. No FK because the
    # target table varies by kind (recurring_transactions for recurring,
    # transactions for transaction, transaction_allocations for distribute…).
    result_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
