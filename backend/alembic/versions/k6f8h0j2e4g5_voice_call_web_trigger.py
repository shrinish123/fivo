"""voice_calls.trigger — allow 'web' (in-browser calls via Bolna's Web Call SDK)

A web call has no phone leg: the browser connects straight to the agent
over WebRTC with a session our backend mints. It still gets a
``voice_calls`` row so tools, webhooks and the Calls page treat it like
any phone call.

Revision ID: k6f8h0j2e4g5
Revises: j5e7g9i1d3f4
Create Date: 2026-10-23 10:00:00.000000
"""
from typing import Sequence, Union

from alembic import op

revision: str = "k6f8h0j2e4g5"
down_revision: Union[str, None] = "j5e7g9i1d3f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_voice_calls_trigger", "voice_calls", type_="check")
    op.create_check_constraint(
        "ck_voice_calls_trigger",
        "voice_calls",
        "trigger IN ('scheduled','manual','inbound','web')",
    )


def downgrade() -> None:
    op.execute("DELETE FROM voice_calls WHERE trigger = 'web'")
    op.drop_constraint("ck_voice_calls_trigger", "voice_calls", type_="check")
    op.create_check_constraint(
        "ck_voice_calls_trigger",
        "voice_calls",
        "trigger IN ('scheduled','manual','inbound')",
    )
