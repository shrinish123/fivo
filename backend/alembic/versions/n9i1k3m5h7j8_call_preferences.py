"""Call preferences: which days the daily call runs, and what calls mention

- users.daily_call_days: a bitmask of local weekdays, bit 0 = Monday …
  bit 6 = Sunday; 127 (every day) keeps today's behaviour.
- users.call_goal_updates: daily calls mention the weekly goal's progress.
- users.call_budget_alerts: calls give the budget heads-up.

Revision ID: n9i1k3m5h7j8
Revises: m8h0j2l4g6i7
Create Date: 2026-10-24 12:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "n9i1k3m5h7j8"
down_revision: Union[str, None] = "m8h0j2l4g6i7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("daily_call_days", sa.SmallInteger(), nullable=False, server_default="127"),
    )
    op.add_column(
        "users",
        sa.Column("call_goal_updates", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "users",
        sa.Column("call_budget_alerts", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    op.drop_column("users", "call_budget_alerts")
    op.drop_column("users", "call_goal_updates")
    op.drop_column("users", "daily_call_days")
