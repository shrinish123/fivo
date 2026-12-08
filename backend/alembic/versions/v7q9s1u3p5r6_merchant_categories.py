"""Where a user wants a merchant's transactions filed

Revision ID: v7q9s1u3p5r6
Revises: u6p8r0t2o4q5
Create Date: 2026-12-08 12:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "v7q9s1u3p5r6"
down_revision: Union[str, None] = "u6p8r0t2o4q5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "merchant_categories",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("merchant_key", sa.String(200), nullable=False),
        sa.Column("merchant_name", sa.String(200), nullable=False),
        sa.Column(
            "category_id",
            sa.Uuid(),
            sa.ForeignKey("categories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "user_id", "merchant_key", name="uq_merchant_categories_user_merchant"
        ),
    )
    op.create_index("ix_merchant_categories_user_id", "merchant_categories", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_merchant_categories_user_id", table_name="merchant_categories")
    op.drop_table("merchant_categories")
