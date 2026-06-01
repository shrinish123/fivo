"""drop transaction.balance_after

Removes the denormalized per-row balance snapshot. Account balance is now
the single source of truth — maintained by create / update / delete via
atomic UPDATE in transaction_service. Per-txn running balance was never
surfaced meaningfully in the UI (10px greyed footnote on web, buried row
on mobile detail), and the stored value was already silently wrong after
edits (update_transaction didn't reconcile it).

Revision ID: f1a3c5d7e9b2
Revises: e8c2a4b6d1f9
Create Date: 2026-06-01 12:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f1a3c5d7e9b2"
down_revision: Union[str, None] = "e8c2a4b6d1f9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("transactions", "balance_after")


def downgrade() -> None:
    op.add_column(
        "transactions",
        sa.Column("balance_after", sa.Numeric(15, 2), nullable=True),
    )
