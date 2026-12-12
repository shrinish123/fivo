import uuid
from datetime import datetime, time

from sqlalchemy import Boolean, DateTime, ForeignKey, SmallInteger, String, Time, false, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, generate_uuid


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=generate_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    tier: Mapped[str] = mapped_column(String(30), nullable=False, default="free")
    preferred_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    timezone: Mapped[str] = mapped_column(String(50), nullable=False, default="UTC")
    # Whether `timezone` is settled: a device reported it, or the user
    # picked it in Settings. Until then the account is on the default and
    # takes the timezone of the next device that names one.
    timezone_set: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Daily check-in call (Bolna). phone_number is E.164 and doubles as the
    # caller identity for inbound calls, hence unique. daily_call_time is in
    # the user's own `timezone`.
    phone_number: Mapped[str | None] = mapped_column(
        String(20), unique=True, index=True, nullable=True
    )
    call_language: Mapped[str] = mapped_column(
        String(10), nullable=False, default="en", server_default="en"
    )
    daily_call_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    daily_call_time: Mapped[time | None] = mapped_column(Time, nullable=True)

    # Weekly review call: opt-in, on weekly_review_day (0 = Monday) at
    # weekly_review_time (default 7 pm), in the user's timezone.
    weekly_review_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    weekly_review_day: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=6, server_default="6"
    )
    weekly_review_time: Mapped[time | None] = mapped_column(Time, nullable=True)

    # Which local weekdays the daily call runs: bit 0 = Monday … bit 6 =
    # Sunday; 127 = every day.
    daily_call_days: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=127, server_default="127"
    )
    # What calls mention: the weekly goal's progress, the budget heads-up.
    call_goal_updates: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    call_budget_alerts: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    # Opt-in: calls may set or change a budget cap (set_budget).
    call_budget_edits: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # Opt-in: the Calls page shows how calls are going (GET /voice-agent/stats).
    call_stats_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # The logging streak on Home, mentioned at the end of a call. On by
    # default (harmless); Settings turns it off.
    streaks_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    # Opt-in: ring once more, call_retry_minutes after a scheduled call
    # goes unanswered (call_scheduler.run_due_retries).
    call_retry_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    call_retry_minutes: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=30, server_default="30"
    )

    # Set on a lender's staff accounts: they see the lender board (/lender).
    lender_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("lenders.id", ondelete="SET NULL"), nullable=True
    )

    # A "Try Fivo" sandbox account (demo_service): seeded, no phone calls,
    # deleted a day after it's made.
    is_demo: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false(), index=True
    )

    # Relationships
    # Not loaded with the user: every request loads the user to check its
    # token, and nothing reads the accounts from it. Loading them there
    # cost each request one more trip to the database. Reading them here
    # raises, so nobody takes an unloaded list for "no accounts": ask
    # account_service.
    accounts = relationship("Account", back_populates="user", lazy="raise")
    transactions = relationship("Transaction", back_populates="user", lazy="noload")
    budgets = relationship("Budget", back_populates="user", lazy="noload")
    categories = relationship("Category", back_populates="user", lazy="noload")
    chat_sessions = relationship("ChatSession", back_populates="user", lazy="noload")
    insights = relationship("Insight", back_populates="user", lazy="noload")
    voice_records = relationship("VoiceRecord", back_populates="user", lazy="noload")

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"
