"""users.is_demo — throwaway sandbox accounts for "Try Fivo"

A visitor (a buildathon judge, say) gets a seeded account without signing
up. Demo accounts can't add a phone number or place phone calls, and are
deleted a day after they're made; every user table cascades on delete.

Revision ID: l7g9i1k3f5h6
Revises: k6f8h0j2e4g5
Create Date: 2026-10-24 09:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "l7g9i1k3f5h6"
down_revision: Union[str, None] = "k6f8h0j2e4g5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_users_is_demo", "users", ["is_demo"])


def downgrade() -> None:
    op.execute("DELETE FROM users WHERE is_demo")
    op.drop_index("ix_users_is_demo", table_name="users")
    op.drop_column("users", "is_demo")
