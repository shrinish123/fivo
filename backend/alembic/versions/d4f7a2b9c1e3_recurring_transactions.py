"""recurring transactions

Adds the recurring_transactions table — rules that materialize into
ordinary transactions on a daily/weekly/monthly/yearly cadence.

Revision ID: d4f7a2b9c1e3
Revises: c3a5e8f9d2b1
Create Date: 2026-05-26 12:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d4f7a2b9c1e3"
down_revision: Union[str, None] = "c3a5e8f9d2b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "recurring_transactions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("merchant_name", sa.String(200), nullable=False),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("transaction_type", sa.String(10), nullable=False),
        sa.Column(
            "payment_method",
            sa.String(20),
            nullable=False,
            server_default="card",
        ),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("frequency", sa.String(10), nullable=False),
        sa.Column(
            "interval", sa.Integer(), nullable=False, server_default="1"
        ),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("next_run_date", sa.Date(), nullable=False),
        sa.Column("last_run_date", sa.Date(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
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
            ["user_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["category_id"], ["categories.id"], ondelete="SET NULL"
        ),
    )
    op.create_index(
        "idx_recurring_user_active_next",
        "recurring_transactions",
        ["user_id", "is_active", "next_run_date"],
    )

    # Link materialized transactions back to the rule that spawned them.
    op.add_column(
        "transactions",
        sa.Column("recurring_transaction_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_txn_recurring",
        "transactions",
        "recurring_transactions",
        ["recurring_transaction_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "idx_txn_recurring",
        "transactions",
        ["recurring_transaction_id"],
    )


def downgrade() -> None:
    op.drop_index("idx_txn_recurring", table_name="transactions")
    op.drop_constraint("fk_txn_recurring", "transactions", type_="foreignkey")
    op.drop_column("transactions", "recurring_transaction_id")
    op.drop_index(
        "idx_recurring_user_active_next", table_name="recurring_transactions"
    )
    op.drop_table("recurring_transactions")
