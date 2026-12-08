import uuid as _uuid
from collections.abc import AsyncGenerator
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, func
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from starlette.requests import HTTPConnection

from app.config import settings

engine = create_async_engine(
    settings.database_url,
    echo=settings.is_development,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
)

async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


def generate_uuid() -> _uuid.UUID:
    return _uuid.uuid4()


# Where a request keeps its session, for CommitBeforeResponse.
_SESSION_KEY = "db_session"


async def get_session(connection: HTTPConnection) -> AsyncGenerator[AsyncSession, None]:
    """One session per request, committed when the request succeeds.

    FastAPI runs the lines after ``yield`` once the response has been
    sent, which is too late to commit: the client would have its 201
    before the row exists, and a failed commit would still have told it
    "saved". So the request's session is kept where
    :class:`CommitBeforeResponse` finds it and commits it first. The
    commit here then has nothing left to do for a plain endpoint; for a
    streaming one it saves what was written while streaming.
    """
    async with async_session_factory() as session:
        setattr(connection.state, _SESSION_KEY, session)
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


class CommitBeforeResponse:
    """Commits the request's session before the first byte of a
    successful response goes out.

    A commit that fails here raises before anything is sent, so the
    client gets a 500, not a success. An error response is left alone:
    by then the session has been rolled back.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_after_commit(message: Any) -> None:
            if message["type"] == "http.response.start" and message["status"] < 400:
                session = (scope.get("state") or {}).get(_SESSION_KEY)
                if session is not None:
                    await session.commit()
            await send(message)

        await self.app(scope, receive, send_after_commit)
