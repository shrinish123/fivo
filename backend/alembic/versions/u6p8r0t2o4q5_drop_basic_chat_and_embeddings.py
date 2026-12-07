"""Drop the plain assistant chat and the transaction embeddings

The Assistant tab now talks to the agent, so only agent sessions exist:
plain-chat sessions go (their messages cascade), and with them the
``kind`` and ``visualization_data`` columns. Nothing reads the embeddings
any more, so their table goes too. The ``vector`` extension is left
installed.

Revision ID: u6p8r0t2o4q5
Revises: t5o7q9s1n3p4
Create Date: 2026-12-07 14:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "u6p8r0t2o4q5"
down_revision: Union[str, None] = "t5o7q9s1n3p4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("DELETE FROM chat_sessions WHERE kind <> 'agent'")
    op.drop_constraint("ck_chat_sessions_kind", "chat_sessions", type_="check")
    op.drop_column("chat_sessions", "kind")
    op.drop_column("chat_messages", "visualization_data")
    op.drop_index("ix_transaction_embeddings_user_id", table_name="transaction_embeddings")
    op.drop_table("transaction_embeddings")


def downgrade() -> None:
    """Brings the columns and the table back, empty: the deleted sessions
    and embeddings are not restored."""
    op.execute(
        """
        CREATE TABLE transaction_embeddings (
            id UUID PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            transaction_id UUID NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
            text TEXT NOT NULL,
            embedding vector(384) NOT NULL,
            model VARCHAR(60) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_txn_embedding_transaction_id UNIQUE (transaction_id)
        )
        """
    )
    op.create_index(
        "ix_transaction_embeddings_user_id", "transaction_embeddings", ["user_id"]
    )
    op.add_column(
        "chat_messages",
        sa.Column("visualization_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "chat_sessions",
        sa.Column("kind", sa.String(length=10), nullable=False, server_default="agent"),
    )
    op.create_check_constraint(
        "ck_chat_sessions_kind", "chat_sessions", "kind IN ('basic','agent')"
    )
