import json
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_factory, get_session
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.chat import (
    ChatMessageCreate,
    ChatMessageListResponse,
    ChatMessageResponse,
    ChatSessionCreate,
    ChatSessionResponse,
)
from app.services import chat_service

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/sessions", response_model=ChatSessionResponse, status_code=201)
async def create_chat_session(
    data: ChatSessionCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChatSessionResponse:
    return await chat_service.create_session(session, user.id, title=data.title)


@router.get("/sessions", response_model=list[ChatSessionResponse])
async def list_chat_sessions(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[ChatSessionResponse]:
    return await chat_service.list_sessions(session, user.id)


@router.get(
    "/sessions/{session_id}/messages",
    response_model=ChatMessageListResponse,
)
async def list_chat_messages(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChatMessageListResponse:
    messages = await chat_service.list_messages(session, user.id, session_id)
    return ChatMessageListResponse(session_id=session_id, messages=messages)


@router.post(
    "/sessions/{session_id}/messages",
    response_model=ChatMessageResponse,
    status_code=201,
)
async def post_chat_message(
    session_id: uuid.UUID,
    data: ChatMessageCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChatMessageResponse:
    msg = await chat_service.add_user_message(session, user.id, session_id, data.content)
    return ChatMessageResponse.model_validate(msg)


@router.post("/sessions/{session_id}/stream")
async def stream_assistant_reply(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
) -> StreamingResponse:
    """SSE endpoint that streams the assistant's reply to the latest user message.

    Uses its own session (not the request-scoped one) so the stream can persist
    state independently of FastAPI's per-request transaction boundary.
    """
    user_id = user.id

    async def event_stream() -> AsyncIterator[bytes]:
        async with async_session_factory() as db:
            try:
                async for kind, payload in chat_service.stream_assistant_reply(
                    db, user_id, session_id
                ):
                    if kind == "delta":
                        body = json.dumps({"text": payload})
                        yield f"event: delta\ndata: {body}\n\n".encode()
                    elif kind == "done":
                        body = json.dumps({"message_id": payload})
                        yield f"event: done\ndata: {body}\n\n".encode()
            except Exception as exc:  # noqa: BLE001 - surface as SSE error event
                body = json.dumps({"message": str(exc)})
                yield f"event: error\ndata: {body}\n\n".encode()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
