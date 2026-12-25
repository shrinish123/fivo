import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, generate_uuid


class ChatFact(Base):
    """Something the user told the agent to keep in mind: a correction, an
    amount set aside or a plan, a rule for its answers (D4 on the design
    board). Kept in the user's words and put in every later prompt, never
    summarized. A correction replaces the fact it corrects."""

    __tablename__ = "chat_facts"
    __table_args__ = (Index("ix_chat_facts_user_active", "user_id", "active"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=generate_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # The chat it belongs to; None for one the user wants in every chat.
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(12), nullable=False)  # correction | plan | rule
    text: Mapped[str] = mapped_column(String(300), nullable=False)
    # tool: the agent called remember; check: the fact check after a turn.
    source: Mapped[str] = mapped_column(String(8), nullable=False)
    replaces_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chat_facts.id", ondelete="SET NULL"), nullable=True
    )
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
