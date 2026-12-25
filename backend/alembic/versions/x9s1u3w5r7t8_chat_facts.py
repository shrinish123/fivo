"""What the user told the chat agent to keep in mind

Revision ID: x9s1u3w5r7t8
Revises: w8r0t2v4q6s7
Create Date: 2026-12-25 15:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "x9s1u3w5r7t8"
down_revision: Union[str, None] = "w8r0t2v4q6s7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "chat_facts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("text", sa.String(length=300), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.Column("replaces_id", sa.Uuid(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["session_id"], ["chat_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["replaces_id"], ["chat_facts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_chat_facts_user_active", "chat_facts", ["user_id", "active"])
    op.create_index("ix_chat_facts_session_id", "chat_facts", ["session_id"])


def downgrade() -> None:
    op.drop_index("ix_chat_facts_session_id", table_name="chat_facts")
    op.drop_index("ix_chat_facts_user_active", table_name="chat_facts")
    op.drop_table("chat_facts")
