"""agent skeleton: chat_sessions.kind/title + chat_messages.tool_uses/results

Adds the two columns the agent service needs to distinguish basic-chat
sessions from agent sessions, plus the two JSONB columns that persist
per-message tool calls + their results for replay/audit. Proposals get
their own table (added in P3 — distribute/recurring writes); P1 only
needs reads.

chat_sessions.title is nullable (auto-generated from first user message
when first agent turn lands).

Revision ID: g2b4d6f8a0c1
Revises: f1a3c5d7e9b2
Create Date: 2026-06-14 12:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "g2b4d6f8a0c1"
down_revision: Union[str, None] = "f1a3c5d7e9b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "chat_sessions",
        sa.Column(
            "kind",
            sa.String(length=10),
            nullable=False,
            server_default="basic",
        ),
    )
    op.create_check_constraint(
        "ck_chat_sessions_kind",
        "chat_sessions",
        "kind IN ('basic','agent')",
    )

    op.add_column(
        "chat_messages",
        sa.Column("tool_uses", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "chat_messages",
        sa.Column(
            "tool_results", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
    )


def downgrade() -> None:
    op.drop_column("chat_messages", "tool_results")
    op.drop_column("chat_messages", "tool_uses")
    op.drop_constraint("ck_chat_sessions_kind", "chat_sessions", type_="check")
    op.drop_column("chat_sessions", "kind")
