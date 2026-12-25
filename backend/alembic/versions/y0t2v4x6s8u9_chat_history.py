"""Chat history: renamed titles stay, and the list pages by last use

Revision ID: y0t2v4x6s8u9
Revises: x9s1u3w5r7t8
Create Date: 2026-12-25 22:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "y0t2v4x6s8u9"
down_revision: Union[str, None] = "x9s1u3w5r7t8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "chat_sessions",
        sa.Column("title_set_by_user", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # When a title was asked for: once per chat, whatever came back.
    op.add_column(
        "chat_sessions", sa.Column("title_written_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index("ix_chat_sessions_user_updated", "chat_sessions", ["user_id", "updated_at"])
    # Chats from before keep the title their first message gave them: a
    # title written from a later turn would describe the wrong thing.
    op.execute("UPDATE chat_sessions SET title_written_at = now()")


def downgrade() -> None:
    op.drop_index("ix_chat_sessions_user_updated", table_name="chat_sessions")
    op.drop_column("chat_sessions", "title_written_at")
    op.drop_column("chat_sessions", "title_set_by_user")
