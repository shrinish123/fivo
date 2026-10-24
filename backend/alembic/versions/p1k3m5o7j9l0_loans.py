"""Loans, EMIs and credit cards

- loans: one row per loan or credit card the user is paying off. The next
  installment is (next_due_date, amount_due); for a card amount_due is the
  statement amount and min_due its minimum.
- loan_payments: each installment paid, with the expense transaction it
  posted (so cash flow counts it) and how it was recorded (app / call).
- A default "Loans & EMIs" category for those transactions.

Revision ID: p1k3m5o7j9l0
Revises: o0j2l4n6i8k9
Create Date: 2026-10-24 21:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "p1k3m5o7j9l0"
down_revision: Union[str, None] = "o0j2l4n6i8k9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "loans",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("lender_name", sa.String(100), nullable=True),
        sa.Column("amount_due", sa.Numeric(15, 2), nullable=False),
        sa.Column("min_due", sa.Numeric(15, 2), nullable=True),
        sa.Column("frequency", sa.String(12), nullable=False, server_default="monthly"),
        sa.Column("next_due_date", sa.Date(), nullable=False),
        sa.Column("outstanding", sa.Numeric(15, 2), nullable=True),
        sa.Column("installments_left", sa.Integer(), nullable=True),
        sa.Column("remind", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_timestamps(),
        sa.CheckConstraint("kind IN ('loan','credit_card')", name="ck_loans_kind"),
        sa.CheckConstraint(
            "frequency IN ('weekly','fortnightly','monthly')", name="ck_loans_frequency"
        ),
    )
    op.create_index(
        "idx_loans_user_active_due", "loans", ["user_id", "is_active", "next_due_date"]
    )

    op.create_table(
        "loan_payments",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("loan_id", UUID, sa.ForeignKey("loans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        # The installment this pays (the loan's next_due_date at the time).
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=False),
        sa.Column("source", sa.String(8), nullable=False, server_default="app"),
        sa.Column(
            "transaction_id",
            UUID,
            sa.ForeignKey("transactions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "voice_call_id",
            UUID,
            sa.ForeignKey("voice_calls.id", ondelete="SET NULL"),
            nullable=True,
        ),
        *_timestamps(),
        sa.CheckConstraint("source IN ('app','call')", name="ck_loan_payments_source"),
        sa.UniqueConstraint("loan_id", "due_date", name="uq_loan_payments_installment"),
    )
    op.create_index("idx_loan_payments_user_paid", "loan_payments", ["user_id", "paid_on"])

    op.execute(
        """
        INSERT INTO categories (id, user_id, name, icon, color, is_default, created_at, updated_at)
        SELECT gen_random_uuid(), NULL, 'Loans & EMIs', 'payments', '#FFB4AB', true, now(), now()
        WHERE NOT EXISTS (
            SELECT 1 FROM categories WHERE user_id IS NULL AND name = 'Loans & EMIs'
        )
        """
    )


def downgrade() -> None:
    op.drop_index("idx_loan_payments_user_paid", table_name="loan_payments")
    op.drop_table("loan_payments")
    op.drop_index("idx_loans_user_active_due", table_name="loans")
    op.drop_table("loans")
