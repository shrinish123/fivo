"""Whether a user's timezone is settled, or still the default

Revision ID: w8r0t2v4q6s7
Revises: v7q9s1u3p5r6
Create Date: 2026-12-12 12:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "w8r0t2v4q6s7"
down_revision: Union[str, None] = "v7q9s1u3p5r6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("timezone_set", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # A real timezone was reported by a device or picked in Settings. An
    # account on UTC (however it is spelled; the same list as
    # local_time.NOWHERE) can't be told from one that was never asked, so
    # it stays open to the next device that names a timezone.
    op.execute(
        "UPDATE users SET timezone_set = true "
        "WHERE timezone NOT IN ('UTC', 'Etc/UTC', 'GMT', 'Etc/GMT')"
    )


def downgrade() -> None:
    op.drop_column("users", "timezone_set")
