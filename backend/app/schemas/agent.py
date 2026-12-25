"""Agent API schemas — request bodies + session/message responses.

SSE events flow over the wire as ``event: <type>\\ndata: <json>\\n\\n``
frames; the per-event payload shapes live here as TypedDicts on the
JS side (``packages/api/src/schemas/agent.ts``) and as constants here
on the Python side so the router stays type-safe.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AgentSessionCreate(BaseModel):
    """POST /agent/sessions body. Title auto-generates on first user msg."""

    title: str | None = Field(default=None, max_length=200)


class AgentSessionResponse(BaseModel):
    """A chat, as the chat list shows it (D5)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime
    # The last reply, cut short (the last message when there is no reply).
    preview: str | None = None
    drafts_waiting: int = 0
    notes: int = 0
    # With a search: the line that matched, around the words searched.
    match: str | None = None


class AgentSessionRename(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class AgentMessageProposal(BaseModel):
    """A draft made in a turn, as the conversation history shows it."""

    id: uuid.UUID
    kind: str
    payload: dict[str, Any]
    # proposed | committed | cancelled | expired. A draft past its expiry
    # reads as expired even before the nightly job flips its row.
    status: str


class AgentMessageResponse(BaseModel):
    """Full replay shape: the message, the agent tool trace and the drafts
    the turn made, in order."""

    id: uuid.UUID
    session_id: uuid.UUID
    role: str
    content: str
    tool_uses: list[dict[str, Any]] | None
    tool_results: list[dict[str, Any]] | None
    proposals: list[AgentMessageProposal]
    created_at: datetime


class AgentMessageListResponse(BaseModel):
    session_id: uuid.UUID
    messages: list[AgentMessageResponse]


class AgentTurnRequest(BaseModel):
    """POST /agent/messages body. ``session_id`` may be omitted on the
    very first turn — the service creates a new session and returns it
    in the first ``message.created`` event."""

    session_id: uuid.UUID | None = None
    content: str = Field(min_length=1, max_length=8000)


# SSE event type literals — kept here for symmetry with the zod schema
# in ``packages/api/src/schemas/agent.ts``.
SSEEventType = Literal[
    "message.created",
    "text.delta",
    "tool.start",
    "tool.result",
    "card.proposal",
    "workspace.update",
    "error",
    "done",
]
