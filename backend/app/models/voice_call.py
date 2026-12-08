import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, generate_uuid


class VoiceCall(TimestampMixin, Base):
    """One Bolna phone call with the user.

    Lifecycle (``status``):
      pending → dialing → <Bolna status> (completed | no-answer | busy | failed …)
      pending → error    (Bolna rejected the dial request)

    A ``web`` call has no phone leg — the browser joins over WebRTC with a
    session we mint — but follows the same lifecycle once connected.

    The row is created *before* dialing so its id can travel to Bolna as
    the ``fivo_call_id`` prompt variable — every tool call during the
    conversation carries it back, which is how tool requests find the
    user and the call's chat session.
    """

    __tablename__ = "voice_calls"
    __table_args__ = (
        CheckConstraint(
            "trigger IN ('scheduled','manual','inbound','web','retry')",
            name="ck_voice_calls_trigger",
        ),
        CheckConstraint("kind IN ('daily','review','reminder')", name="ck_voice_calls_kind"),
        # At most one scheduled call per user per local day — the
        # scheduler leans on this instead of a lock.
        Index(
            "uq_voice_calls_scheduled_per_day",
            "user_id",
            "call_date",
            "kind",
            unique=True,
            postgresql_where=text("trigger = 'scheduled'"),
        ),
        # …and at most one retry of it (call_scheduler.run_due_retries).
        Index(
            "uq_voice_calls_retry_per_day",
            "user_id",
            "call_date",
            "kind",
            unique=True,
            postgresql_where=text("trigger = 'retry'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=generate_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # The chat session holding this call's turns and drafts. It belongs
    # to the call and is read from Calls; the Assistant's history leaves
    # it out (agent_service.list_agent_sessions).
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="SET NULL"), nullable=True
    )
    # scheduled | manual | inbound | web | retry (a scheduled call nobody
    # picked up, rung once more)
    trigger: Mapped[str] = mapped_column(String(10), nullable=False)
    # daily = the evening check-in; review = the weekly recap + goal call;
    # reminder = a short call about an EMI or card bill coming due.
    kind: Mapped[str] = mapped_column(
        String(10), nullable=False, default="daily", server_default="daily"
    )
    # The user's *local* date — what "one scheduled call a day" is keyed on.
    call_date: Mapped[date] = mapped_column(Date, nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    bolna_execution_id: Mapped[str | None] = mapped_column(
        String(64), unique=True, index=True, nullable=True
    )
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    recording_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
