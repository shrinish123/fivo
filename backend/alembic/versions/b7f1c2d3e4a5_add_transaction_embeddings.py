"""add transaction embeddings (pgvector)

Revision ID: b7f1c2d3e4a5
Revises: ae46352ff0c4
Create Date: 2026-05-22 02:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "b7f1c2d3e4a5"
down_revision: Union[str, None] = "ae46352ff0c4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "transaction_embeddings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("transaction_id", sa.Uuid(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.Column("model", sa.String(length=60), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["transaction_id"], ["transactions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("transaction_id", name="uq_txn_embedding_transaction_id"),
    )
    op.create_index(
        "ix_transaction_embeddings_user_id",
        "transaction_embeddings",
        ["user_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_transaction_embeddings_user_id", table_name="transaction_embeddings"
    )
    op.drop_table("transaction_embeddings")
    # Leave the extension in place; other artifacts could depend on it.
