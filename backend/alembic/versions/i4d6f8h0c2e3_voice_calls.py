"""voice calls — daily check-in call settings + per-call log

Adds the call preferences to ``users`` (phone, call language, daily call
toggle + local time) and a ``voice_calls`` table with one row per Bolna
call. The scheduler inserts the row *before* dialing; the partial unique
index on (user_id, call_date) for trigger='scheduled' is what guarantees
at most one scheduled call per user per local day, even if two scheduler
loops race.

Revision ID: i4d6f8h0c2e3
Revises: h3c5e7g9b1d2
Create Date: 2026-10-20 12:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "i4d6f8h0c2e3"
down_revision: Union[str, None] = "h3c5e7g9b1d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("phone_number", sa.String(length=20), nullable=True))
    op.create_index("ix_users_phone_number", "users", ["phone_number"], unique=True)
    op.add_column(
        "users",
        sa.Column(
            "call_language",
            sa.String(length=10),
            nullable=False,
            server_default="en",
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "daily_call_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column("users", sa.Column("daily_call_time", sa.Time(), nullable=True))

    op.create_table(
        "voice_calls",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # Chat session the call's proposals + transcript hang off.
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("chat_sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("trigger", sa.String(length=10), nullable=False),
        sa.Column("call_date", sa.Date(), nullable=False),
        sa.Column("language", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("bolna_execution_id", sa.String(length=64), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("cost", sa.Numeric(10, 4), nullable=True),
        sa.Column("recording_url", sa.Text(), nullable=True),
        sa.Column("transcript", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "trigger IN ('scheduled','manual','inbound')", name="ck_voice_calls_trigger"
        ),
    )
    op.create_index("ix_voice_calls_user_id", "voice_calls", ["user_id"])
    op.create_index(
        "ix_voice_calls_bolna_execution_id",
        "voice_calls",
        ["bolna_execution_id"],
        unique=True,
    )
    op.create_index(
        "uq_voice_calls_scheduled_per_day",
        "voice_calls",
        ["user_id", "call_date"],
        unique=True,
        postgresql_where=sa.text("trigger = 'scheduled'"),
    )


def downgrade() -> None:
    op.drop_index("uq_voice_calls_scheduled_per_day", table_name="voice_calls")
    op.drop_index("ix_voice_calls_bolna_execution_id", table_name="voice_calls")
    op.drop_index("ix_voice_calls_user_id", table_name="voice_calls")
    op.drop_table("voice_calls")
    op.drop_column("users", "daily_call_time")
    op.drop_column("users", "daily_call_enabled")
    op.drop_column("users", "call_language")
    op.drop_index("ix_users_phone_number", table_name="users")
    op.drop_column("users", "phone_number")
