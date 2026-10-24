"""transactions.voice_call_id — which phone call logged this transaction

NULL for everything not saved during a Bolna call. Set by the call's
``confirm_staged`` tool so the UI can badge call-logged transactions and
link each one back to the call (transcript + recording).

Revision ID: j5e7g9i1d3f4
Revises: i4d6f8h0c2e3
Create Date: 2026-10-21 04:30:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "j5e7g9i1d3f4"
down_revision: Union[str, None] = "i4d6f8h0c2e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("transactions", sa.Column("voice_call_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_transactions_voice_call_id",
        "transactions",
        "voice_calls",
        ["voice_call_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_transactions_voice_call_id", "transactions", ["voice_call_id"])
    # Backfill calls made before this column existed: a call's committed
    # transaction proposals live in the call's chat session.
    op.execute(
        """
        UPDATE transactions t
        SET voice_call_id = vc.id
        FROM agent_proposals ap
        JOIN voice_calls vc ON vc.session_id = ap.session_id
        WHERE ap.result_id = t.id
          AND ap.kind = 'transaction'
          AND ap.status = 'committed'
        """
    )


def downgrade() -> None:
    op.drop_index("ix_transactions_voice_call_id", table_name="transactions")
    op.drop_constraint("fk_transactions_voice_call_id", "transactions", type_="foreignkey")
    op.drop_column("transactions", "voice_call_id")
