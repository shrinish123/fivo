import uuid
from collections.abc import AsyncIterator

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.chat import ChatMessage, ChatSession
from app.rag import retriever as rag_retriever
from app.schemas.chat import (
    ChatMessageResponse,
    ChatSessionResponse,
)
from app.services import ai_service

MAX_HISTORY_MESSAGES = 20
RAG_TOP_K = 5


async def create_session(
    session: AsyncSession, user_id: uuid.UUID, *, title: str | None = None
) -> ChatSessionResponse:
    chat = ChatSession(user_id=user_id, title=title)
    session.add(chat)
    await session.flush()
    await session.refresh(chat)
    return ChatSessionResponse.model_validate(chat)


async def list_sessions(
    session: AsyncSession, user_id: uuid.UUID
) -> list[ChatSessionResponse]:
    result = await session.execute(
        select(ChatSession)
        .where(ChatSession.user_id == user_id)
        .order_by(desc(ChatSession.updated_at))
    )
    return [ChatSessionResponse.model_validate(s) for s in result.scalars().all()]


async def _get_session_for_user(
    session: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> ChatSession:
    result = await session.execute(
        select(ChatSession).where(
            ChatSession.id == session_id, ChatSession.user_id == user_id
        )
    )
    chat = result.scalar_one_or_none()
    if not chat:
        raise NotFoundError("Chat session", str(session_id))
    return chat


async def list_messages(
    session: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> list[ChatMessageResponse]:
    await _get_session_for_user(session, user_id, session_id)
    result = await session.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at)
    )
    return [ChatMessageResponse.model_validate(m) for m in result.scalars().all()]


async def add_user_message(
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    content: str,
) -> ChatMessage:
    await _get_session_for_user(session, user_id, session_id)
    msg = ChatMessage(session_id=session_id, role="user", content=content)
    session.add(msg)
    await session.flush()
    await session.refresh(msg)
    return msg


async def _load_history(
    session: AsyncSession, session_id: uuid.UUID
) -> list[dict[str, str]]:
    result = await session.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(desc(ChatMessage.created_at))
        .limit(MAX_HISTORY_MESSAGES)
    )
    rows = list(result.scalars().all())
    rows.reverse()
    return [{"role": m.role, "content": m.content} for m in rows]


async def stream_assistant_reply(
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> AsyncIterator[tuple[str, str]]:
    """Yield ('delta', text) chunks then a final ('done', message_id) event.

    Caller is responsible for the SSE wire format. This function persists the
    final assistant message before yielding 'done'.
    """
    await _get_session_for_user(session, user_id, session_id)
    history = await _load_history(session, session_id)

    # Pull RAG context from the most recent user turn so the assistant can
    # cite real transactions. Soft-fail: any retrieval error just means no
    # extra context, never a broken stream.
    rag_block = ""
    last_user = next(
        (m["content"] for m in reversed(history) if m.get("role") == "user"),
        None,
    )
    if last_user:
        try:
            hits = await rag_retriever.similar_transactions(
                session, user_id, query=last_user, k=RAG_TOP_K
            )
            rag_block = rag_retriever.format_context_block(hits)
        except Exception:  # noqa: BLE001
            rag_block = ""

    system_prompt = ai_service.SYSTEM_PROMPT
    if rag_block:
        system_prompt = system_prompt + "\n\n" + rag_block

    pieces: list[str] = []
    async for chunk in ai_service.stream_chat(history, system=system_prompt):
        pieces.append(chunk)
        yield ("delta", chunk)

    final_text = "".join(pieces).strip() or "(no response)"
    assistant_msg = ChatMessage(
        session_id=session_id, role="assistant", content=final_text
    )
    session.add(assistant_msg)
    await session.flush()
    await session.commit()
    yield ("done", str(assistant_msg.id))
