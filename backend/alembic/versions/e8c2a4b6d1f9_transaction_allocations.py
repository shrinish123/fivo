"""transaction allocations

Adds the transaction_allocations table — a per-period slice of a
transaction's amount used to distribute a single one-time spend's budget
impact across multiple months (e.g. spreading a vacation cost). The source
transaction is left untouched; analytics queries that compute monthly views
use these rows instead of the source amount when present.

Revision ID: e8c2a4b6d1f9
Revises: d4f7a2b9c1e3
Create Date: 2026-05-28 12:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e8c2a4b6d1f9"
down_revision: Union[str, None] = "d4f7a2b9c1e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "transaction_allocations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("transaction_id", sa.Uuid(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False),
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
            onupdate=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"], ["transactions.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint(
            "transaction_id", "period_start", name="uq_alloc_txn_period"
        ),
    )
    op.create_index(
        "idx_alloc_transaction_id",
        "transaction_allocations",
        ["transaction_id"],
    )
    op.create_index(
        "idx_alloc_period_start",
        "transaction_allocations",
        ["period_start"],
    )


def downgrade() -> None:
    op.drop_index(
        "idx_alloc_period_start", table_name="transaction_allocations"
    )
    op.drop_index(
        "idx_alloc_transaction_id", table_name="transaction_allocations"
    )
    op.drop_table("transaction_allocations")
