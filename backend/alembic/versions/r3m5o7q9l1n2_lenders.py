"""Lenders: organisations, their staff, and borrowers who share with them

- lenders: an MFI / NBFC branch. is_demo marks the shared demo branch.
- users.lender_id: set on a lender's staff accounts (who see /lender).
- borrower_links: a borrower and a lender. status invited → active (the
  borrower consented) → revoked. Lenders only ever see weekly totals and
  flags of active links, never line items.

Revision ID: r3m5o7q9l1n2
Revises: q2l4n6p8k0m1
Create Date: 2026-10-25 00:30:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "r3m5o7q9l1n2"
down_revision: Union[str, None] = "q2l4n6p8k0m1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "lenders",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("branch", sa.String(100), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
        # The local date the demo branch's borrowers were last generated.
        sa.Column("seeded_on", sa.Date(), nullable=True),
        *_timestamps(),
    )
    op.add_column(
        "users",
        sa.Column(
            "lender_id", UUID, sa.ForeignKey("lenders.id", ondelete="SET NULL"), nullable=True
        ),
    )
    op.create_table(
        "borrower_links",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "lender_id", UUID, sa.ForeignKey("lenders.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="invited"),
        sa.Column("consented_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "status IN ('invited','active','revoked')", name="ck_borrower_links_status"
        ),
        sa.UniqueConstraint("lender_id", "user_id", name="uq_borrower_links_pair"),
    )
    op.create_index("idx_borrower_links_lender_status", "borrower_links", ["lender_id", "status"])


def downgrade() -> None:
    op.drop_index("idx_borrower_links_lender_status", table_name="borrower_links")
    op.drop_table("borrower_links")
    op.drop_column("users", "lender_id")
    op.drop_table("lenders")
