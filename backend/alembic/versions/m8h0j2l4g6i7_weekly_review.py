"""Weekly review call: voice_calls.kind, weekly_goals, review settings

A review call recaps the last seven days and ends with the user setting a
goal for the next seven (weekly_goals); the daily calls then speak to that
goal. It's the same Bolna agent: `kind` picks which brief the call gets.

The once-a-day guard for scheduled calls now counts per kind, so a Sunday
can have both its daily check-in and its review.

Revision ID: m8h0j2l4g6i7
Revises: l7g9i1k3f5h6
Create Date: 2026-10-24 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "m8h0j2l4g6i7"
down_revision: Union[str, None] = "l7g9i1k3f5h6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "voice_calls",
        sa.Column("kind", sa.String(length=10), nullable=False, server_default="daily"),
    )
    op.create_check_constraint("ck_voice_calls_kind", "voice_calls", "kind IN ('daily','review')")
    op.drop_index("uq_voice_calls_scheduled_per_day", table_name="voice_calls")
    op.create_index(
        "uq_voice_calls_scheduled_per_day",
        "voice_calls",
        ["user_id", "call_date", "kind"],
        unique=True,
        postgresql_where=sa.text("trigger = 'scheduled'"),
    )

    op.create_table(
        "weekly_goals",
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
        # NULL = a cap on all spending, else on that category.
        sa.Column(
            "category_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("categories.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False),
        # The seven local days the goal covers, inclusive.
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        # The review call it was set on, if any.
        sa.Column(
            "call_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("voice_calls.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("user_id", "start_date", name="uq_weekly_goals_user_start"),
    )
    op.create_index("ix_weekly_goals_user_id", "weekly_goals", ["user_id"])

    op.add_column(
        "users",
        sa.Column(
            "weekly_review_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    # 0 = Monday … 6 = Sunday, in the user's timezone.
    op.add_column(
        "users",
        sa.Column("weekly_review_day", sa.SmallInteger(), nullable=False, server_default="6"),
    )
    op.add_column("users", sa.Column("weekly_review_time", sa.Time(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "weekly_review_time")
    op.drop_column("users", "weekly_review_day")
    op.drop_column("users", "weekly_review_enabled")
    op.drop_index("ix_weekly_goals_user_id", table_name="weekly_goals")
    op.drop_table("weekly_goals")
    op.execute("DELETE FROM voice_calls WHERE kind = 'review'")
    op.drop_index("uq_voice_calls_scheduled_per_day", table_name="voice_calls")
    op.create_index(
        "uq_voice_calls_scheduled_per_day",
        "voice_calls",
        ["user_id", "call_date"],
        unique=True,
        postgresql_where=sa.text("trigger = 'scheduled'"),
    )
    op.drop_constraint("ck_voice_calls_kind", "voice_calls", type_="check")
    op.drop_column("voice_calls", "kind")
