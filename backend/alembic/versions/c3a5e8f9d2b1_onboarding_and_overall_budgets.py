"""onboarding + overall budgets

- users.onboarded_at (DateTime, nullable) — gates the onboarding modal.
- users.preferred_currency default flips from USD to INR (server default;
  signup also passes it explicitly).
- budgets.category_id becomes NULLABLE so a single row can represent an
  "overall" budget across all categories.

Revision ID: c3a5e8f9d2b1
Revises: b7f1c2d3e4a5
Create Date: 2026-05-23 22:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3a5e8f9d2b1"
down_revision: Union[str, None] = "b7f1c2d3e4a5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("onboarded_at", sa.DateTime(timezone=True), nullable=True),
    )
    # New server default for preferred_currency. Existing rows are not
    # back-filled — they keep whatever they had. New signups via the API
    # also pass the currency explicitly, so this just guards direct INSERTs.
    op.alter_column(
        "users",
        "preferred_currency",
        server_default="INR",
        existing_type=sa.String(length=3),
        existing_nullable=False,
    )
    op.alter_column(
        "budgets",
        "category_id",
        existing_type=sa.Uuid(),
        nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "budgets",
        "category_id",
        existing_type=sa.Uuid(),
        nullable=False,
    )
    op.alter_column(
        "users",
        "preferred_currency",
        server_default="USD",
        existing_type=sa.String(length=3),
        existing_nullable=False,
    )
    op.drop_column("users", "onboarded_at")
