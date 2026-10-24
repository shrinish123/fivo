"""Streaks (on by default) and missed-call retry (opt-in)

- users.streaks_enabled: show the logging streak and let calls mention it;
  on for everyone, turn off in Settings.
- users.call_retry_enabled / call_retry_minutes: ring once more, that many
  minutes after a scheduled call goes unanswered.
- voice_calls.trigger gains 'retry'; at most one retry per user, local day
  and kind (same partial-unique trick as the scheduled call).

Revision ID: o0j2l4n6i8k9
Revises: n9i1k3m5h7j8
Create Date: 2026-10-24 18:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "o0j2l4n6i8k9"
down_revision: Union[str, None] = "n9i1k3m5h7j8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("streaks_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "users",
        sa.Column("call_retry_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "users",
        sa.Column("call_retry_minutes", sa.SmallInteger(), nullable=False, server_default="30"),
    )
    op.drop_constraint("ck_voice_calls_trigger", "voice_calls", type_="check")
    op.create_check_constraint(
        "ck_voice_calls_trigger",
        "voice_calls",
        "trigger IN ('scheduled','manual','inbound','web','retry')",
    )
    op.create_index(
        "uq_voice_calls_retry_per_day",
        "voice_calls",
        ["user_id", "call_date", "kind"],
        unique=True,
        postgresql_where=sa.text("trigger = 'retry'"),
    )


def downgrade() -> None:
    op.drop_index("uq_voice_calls_retry_per_day", table_name="voice_calls")
    op.execute("DELETE FROM voice_calls WHERE trigger = 'retry'")
    op.drop_constraint("ck_voice_calls_trigger", "voice_calls", type_="check")
    op.create_check_constraint(
        "ck_voice_calls_trigger",
        "voice_calls",
        "trigger IN ('scheduled','manual','inbound','web')",
    )
    op.drop_column("users", "call_retry_minutes")
    op.drop_column("users", "call_retry_enabled")
    op.drop_column("users", "streaks_enabled")
