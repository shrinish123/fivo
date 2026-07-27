"""agent_proposals — confirmation-card persistence

Adds the table that backs every write proposal the agent emits. The
planner builds a payload via ``propose_*`` tools; that tool persists a
row here in status 'proposed'. The frontend renders a confirmation card
from the payload; on Save the user POSTs ``/agent/proposals/{id}/commit``
which dispatches the real service mutation by ``kind`` and flips status
to 'committed'.

24h TTL is enforced at commit time: a row older than expires_at fails the
commit. P9 adds a nightly Celery sweep to auto-expire stale rows.

Revision ID: h3c5e7g9b1d2
Revises: g2b4d6f8a0c1
Create Date: 2026-06-14 14:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "h3c5e7g9b1d2"
down_revision: Union[str, None] = "g2b4d6f8a0c1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "agent_proposals",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("chat_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # message_id is nullable: the proposal is created mid-planning,
        # but the assistant ChatMessage row only lands after the reply
        # stream completes. We back-fill message_id at done time.
        sa.Column(
            "message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("chat_messages.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="proposed",
        ),
        # result_id points to the persisted resource after commit
        # (recurring_transactions.id for kind='recurring', etc.). Not an
        # FK because the target table varies by kind.
        sa.Column(
            "result_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "committed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False,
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
        sa.CheckConstraint(
            "kind IN ('distribute','recurring','audit','transaction','budget')",
            name="ck_agent_proposals_kind",
        ),
        sa.CheckConstraint(
            "status IN ('proposed','committed','cancelled','expired')",
            name="ck_agent_proposals_status",
        ),
    )
    op.create_index(
        "idx_agent_proposals_user_status",
        "agent_proposals",
        ["user_id", "status", "created_at"],
        postgresql_ops={"created_at": "DESC"},
    )


def downgrade() -> None:
    op.drop_index("idx_agent_proposals_user_status", table_name="agent_proposals")
    op.drop_table("agent_proposals")
