"""Agent HTTP routes.

POST /agent/messages is the SSE streamer. The other routes are plain
REST: list sessions, replay messages.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_factory, get_session
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.agent import (
    AgentMessageListResponse,
    AgentSessionCreate,
    AgentSessionResponse,
    AgentTurnRequest,
)
from app.services import agent_service

router = APIRouter(prefix="/agent", tags=["agent"])


@router.post("/sessions", response_model=AgentSessionResponse, status_code=201)
async def create_agent_session(
    data: AgentSessionCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AgentSessionResponse:
    chat = await agent_service.create_session(session, user.id, title=data.title)
    return AgentSessionResponse.model_validate(chat)


@router.get("/sessions", response_model=list[AgentSessionResponse])
async def list_agent_sessions(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[AgentSessionResponse]:
    sessions = await agent_service.list_agent_sessions(session, user.id)
    return [AgentSessionResponse.model_validate(s) for s in sessions]


@router.get(
    "/sessions/{session_id}/messages",
    response_model=AgentMessageListResponse,
)
async def list_agent_messages(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AgentMessageListResponse:
    messages = await agent_service.list_messages(session, user.id, session_id)
    return AgentMessageListResponse(session_id=session_id, messages=messages)


@router.get("/sessions/{session_id}/facts")
async def list_agent_facts(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[dict[str, object]]:
    """What the agent keeps in mind in this chat: its own notes and the
    ones the user wants in every chat."""
    return await agent_service.list_facts(session, user.id, session_id)


@router.delete("/facts/{fact_id}", status_code=204)
async def delete_agent_fact(
    fact_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    await agent_service.forget_fact(session, user.id, fact_id)
    await session.commit()


@router.post("/messages")
async def stream_agent_turn(
    data: AgentTurnRequest,
    user: User = Depends(get_current_user),
) -> StreamingResponse:
    """SSE endpoint — streams the planning loop + reply for one user turn."""
    user_id = user.id
    session_id = data.session_id
    user_text = data.content

    async def event_stream() -> AsyncIterator[bytes]:
        # Own session so streaming isn't bounded by FastAPI's per-request
        # transaction. agent_service handles its own commit boundary.
        async with async_session_factory() as db:
            result = await db.execute(select(User).where(User.id == user_id))
            db_user = result.scalar_one_or_none()
            if db_user is None:
                # Shouldn't happen — auth dep already proved this user exists.
                yield agent_service._sse(  # noqa: SLF001 — same module
                    "error",
                    {
                        "code": "user_missing",
                        "message": "user not found in agent session",
                        "retriable": False,
                    },
                )
                return
            async for chunk in agent_service.run_turn(
                db,
                db_user,
                session_id=session_id,
                user_text=user_text,
            ):
                yield chunk

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# --- Proposal commit / cancel ----------------------------------------------


class AgentProposalCommitRequest(BaseModel):
    edits: dict[str, object] | None = None


@router.post("/proposals/{proposal_id}/commit", status_code=200)
async def commit_agent_proposal(
    proposal_id: uuid.UUID,
    data: AgentProposalCommitRequest | None = None,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Commit a pending proposal. Body: ``{edits?: {...}}`` — any user
    edits from the card UI are merged over the persisted payload."""
    edits = data.edits if data else None
    try:
        return await agent_service.commit_proposal(session, user.id, proposal_id, edits=edits)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/proposals/{proposal_id}/cancel", status_code=200)
async def cancel_agent_proposal(
    proposal_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    try:
        return await agent_service.cancel_proposal(session, user.id, proposal_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/actions/recent")
async def list_recent_agent_actions(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[dict[str, object]]:
    """Feeds the Hub 'Recent actions' list with the user's most recent
    committed agent proposals."""
    return await agent_service.list_recent_actions(session, user.id, limit=5)
