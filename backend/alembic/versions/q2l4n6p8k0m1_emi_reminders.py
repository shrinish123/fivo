"""EMI reminder calls and promises to pay

- voice_calls.kind gains 'reminder': a short call the day before an
  installment is due (loans.remind), or the day after it's missed.
- loan_promises: what the borrower said they'd do about an installment
  (will_pay / partial / cannot, how much, by when, why), from a call.

Revision ID: q2l4n6p8k0m1
Revises: p1k3m5o7j9l0
Create Date: 2026-10-24 23:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "q2l4n6p8k0m1"
down_revision: Union[str, None] = "p1k3m5o7j9l0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.drop_constraint("ck_voice_calls_kind", "voice_calls", type_="check")
    op.create_check_constraint(
        "ck_voice_calls_kind", "voice_calls", "kind IN ('daily','review','reminder')"
    )
    op.create_table(
        "loan_promises",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("loan_id", UUID, sa.ForeignKey("loans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        # The installment it's about (the loan's next_due_date then).
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("intent", sa.String(10), nullable=False),
        sa.Column("amount", sa.Numeric(15, 2), nullable=True),
        sa.Column("pay_by", sa.Date(), nullable=True),
        sa.Column("reason", sa.String(300), nullable=True),
        sa.Column(
            "voice_call_id",
            UUID,
            sa.ForeignKey("voice_calls.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "intent IN ('will_pay','partial','cannot')", name="ck_loan_promises_intent"
        ),
    )
    op.create_index("idx_loan_promises_loan_due", "loan_promises", ["loan_id", "due_date"])


def downgrade() -> None:
    op.drop_index("idx_loan_promises_loan_due", table_name="loan_promises")
    op.drop_table("loan_promises")
    op.execute("DELETE FROM voice_calls WHERE kind = 'reminder'")
    op.drop_constraint("ck_voice_calls_kind", "voice_calls", type_="check")
    op.create_check_constraint("ck_voice_calls_kind", "voice_calls", "kind IN ('daily','review')")
