"""Two more opt-ins: change budgets on a call, and see how calls are going

- users.call_budget_edits: calls may set or change a budget cap
  (set_budget), after reading it back. Off by default.
- users.call_stats_enabled: the Calls page shows answer rate, call length,
  items per call and days logged. Off by default.

Revision ID: s4n6p8r0m2o3
Revises: r3m5o7q9l1n2
Create Date: 2026-10-25 12:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "s4n6p8r0m2o3"
down_revision: Union[str, None] = "r3m5o7q9l1n2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("call_budget_edits", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "users",
        sa.Column("call_stats_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("users", "call_stats_enabled")
    op.drop_column("users", "call_budget_edits")
