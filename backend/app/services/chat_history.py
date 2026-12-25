"""The chat list (D5 on the design board): the user's Assistant chats,
newest first, a page at a time, with what each needs to be told apart
without opening it; search, rename and delete.

Phone calls keep their turns in a chat too; those belong to Calls and are
left out here, and can't be renamed or deleted from here.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, and_, delete, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.models.agent_proposal import AgentProposal
from app.models.chat import ChatMessage, ChatSession
from app.models.chat_fact import ChatFact
from app.models.voice_call import VoiceCall

PAGE = 30
MAX_PAGE = 100
PREVIEW_CHARS = 90
# Characters of context on each side of a search hit.
MATCH_SIDE = 50
MAX_TITLE = 200


@dataclass
class Row:
    id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime
    preview: str | None
    drafts_waiting: int
    notes: int
    match: str | None


def _not_a_call(user_id: uuid.UUID) -> Any:
    return ~exists().where(
        # By user first: that column is indexed, session_id is not.
        VoiceCall.user_id == user_id,
        VoiceCall.session_id == ChatSession.id,
    )


def _like(q: str) -> str:
    """``q`` as a case-insensitive contains pattern, its wildcards literal."""
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def list_chats(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    q: str | None = None,
    before: datetime | None = None,
    before_id: uuid.UUID | None = None,
    limit: int = PAGE,
) -> list[Row]:
    """A page of the user's chats, newest first. ``before`` and
    ``before_id`` are the last row of the previous page (two chats can
    share a time, so the id breaks the tie). ``q`` keeps chats whose title
    or messages contain it, and says where."""
    limit = max(1, min(limit, MAX_PAGE))
    q = " ".join((q or "").split()) or None
    cond = [ChatSession.user_id == user_id, _not_a_call(user_id)]
    if before is not None and before_id is not None:
        cond.append(
            or_(
                ChatSession.updated_at < before,
                and_(ChatSession.updated_at == before, ChatSession.id < before_id),
            )
        )
    elif before is not None:
        cond.append(ChatSession.updated_at < before)
    if q is not None:
        pattern = _like(q)
        cond.append(
            or_(
                ChatSession.title.ilike(pattern, escape="\\"),
                exists().where(
                    ChatMessage.session_id == ChatSession.id,
                    ChatMessage.content.ilike(pattern, escape="\\"),
                ),
            )
        )
    chats = list(
        (
            await db.execute(
                select(ChatSession)
                .where(*cond)
                .order_by(ChatSession.updated_at.desc(), ChatSession.id.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    if not chats:
        return []
    ids = [c.id for c in chats]
    previews = await _previews(db, ids)
    drafts = await _counts(
        db,
        select(AgentProposal.session_id, func.count())
        .where(
            AgentProposal.session_id.in_(ids),
            AgentProposal.status == "proposed",
            AgentProposal.expires_at > datetime.now(UTC),
        )
        .group_by(AgentProposal.session_id),
    )
    notes = await _counts(
        db,
        select(ChatFact.session_id, func.count())
        .where(ChatFact.session_id.in_(ids), ChatFact.active.is_(True))
        .group_by(ChatFact.session_id),
    )
    matches = await _matches(db, ids, q) if q is not None else {}
    return [
        Row(
            id=c.id,
            title=c.title,
            created_at=c.created_at,
            updated_at=c.updated_at,
            preview=previews.get(c.id),
            drafts_waiting=drafts.get(c.id, 0),
            notes=notes.get(c.id, 0),
            match=None
            if q is not None and q.lower() in (c.title or "").lower()
            else matches.get(c.id),
        )
        for c in chats
    ]


async def _counts(db: AsyncSession, stmt: Any) -> dict[uuid.UUID, int]:
    return {sid: int(n) for sid, n in (await db.execute(stmt)).all()}


async def _previews(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Each chat's last reply, cut short; its last message of any kind
    when it has no reply yet."""
    out: dict[uuid.UUID, str] = {}
    for role in ("assistant", None):
        missing = [i for i in ids if i not in out]
        if not missing:
            break
        cond: list[ColumnElement[bool]] = [ChatMessage.session_id.in_(missing)]
        if role is not None:
            cond.append(ChatMessage.role == role)
        rows = (
            await db.execute(
                select(ChatMessage.session_id, ChatMessage.content)
                .where(*cond)
                .order_by(ChatMessage.session_id, ChatMessage.created_at.desc())
                .distinct(ChatMessage.session_id)
            )
        ).all()
        for sid, content in rows:
            out[sid] = _cut(content, PREVIEW_CHARS)
    return out


async def _matches(db: AsyncSession, ids: list[uuid.UUID], q: str) -> dict[uuid.UUID, str]:
    """For each chat, the newest message containing ``q``, around the hit."""
    rows = (
        await db.execute(
            select(ChatMessage.session_id, ChatMessage.content)
            .where(
                ChatMessage.session_id.in_(ids), ChatMessage.content.ilike(_like(q), escape="\\")
            )
            .order_by(ChatMessage.session_id, ChatMessage.created_at.desc())
            .distinct(ChatMessage.session_id)
        )
    ).all()
    return {sid: _around(content, q) for sid, content in rows}


def _cut(text: str, n: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _around(text: str, q: str) -> str:
    text = " ".join(text.split())
    at = text.lower().find(q.lower())
    if at < 0:
        return _cut(text, PREVIEW_CHARS)
    start = max(0, at - MATCH_SIDE)
    end = min(len(text), at + len(q) + MATCH_SIDE)
    return ("…" if start > 0 else "") + text[start:end].strip() + ("…" if end < len(text) else "")


async def _own_chat(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID) -> ChatSession:
    chat = (
        await db.execute(
            select(ChatSession).where(
                ChatSession.id == session_id,
                ChatSession.user_id == user_id,
                _not_a_call(user_id),
            )
        )
    ).scalar_one_or_none()
    if chat is None:
        raise NotFoundError("Chat", str(session_id))
    return chat


async def rename(
    db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID, title: str
) -> ChatSession:
    """The user's own title; the written-for-you title never replaces it."""
    title = " ".join(title.split())
    if not title:
        raise ValidationError("A chat needs a title")
    chat = await _own_chat(db, user_id, session_id)
    await db.execute(
        update(ChatSession)
        .where(ChatSession.id == chat.id)
        # updated_at set to itself: renaming is not using the chat, so it
        # keeps its place in the list.
        .values(title=title[:MAX_TITLE], title_set_by_user=True, updated_at=ChatSession.updated_at)
        .execution_options(synchronize_session=False)
    )
    await db.refresh(chat)
    return chat


async def remove(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID) -> None:
    """Delete the chat: its messages, drafts and notes for this chat go with
    it. What was saved from it (transactions, budgets, rules) stays, and so
    do the user's notes for every chat."""
    chat = await _own_chat(db, user_id, session_id)
    await db.execute(
        delete(ChatFact).where(and_(ChatFact.session_id == chat.id, ChatFact.user_id == user_id))
    )
    # The database removes its messages and drafts (ON DELETE CASCADE).
    await db.execute(delete(ChatSession).where(ChatSession.id == chat.id))
