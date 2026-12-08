"""A response goes out only after what it reports is committed.

FastAPI closes a request's dependencies after the response has been sent,
so the session's commit used to land a moment after the client had its
201. A client that read straight back could find nothing there: the demo
sign-in returned a token whose user did not exist yet.
"""

from __future__ import annotations

import asyncio
import json
import uuid

import pytest
from sqlalchemy import select

from app.core.database import async_session_factory
from app.models.user import User


def _request_then_silence():
    """An ASGI ``receive``: the (empty) request body once, then nothing,
    as from a client that stays connected and sends no more."""
    sent = False

    async def receive() -> dict:
        nonlocal sent
        if sent:
            await asyncio.Event().wait()
        sent = True
        return {"type": "http.request", "body": b"", "more_body": False}

    return receive


async def _exists(user_id: str) -> bool:
    async with async_session_factory() as session:
        found = await session.execute(select(User.id).where(User.id == uuid.UUID(user_id)))
        return found.scalar_one_or_none() is not None


@pytest.mark.asyncio
async def test_the_account_exists_by_the_time_its_token_is_sent() -> None:
    from app.main import app

    seen: dict = {}

    receive = _request_then_silence()

    async def send(message: dict) -> None:
        if message["type"] == "http.response.start":
            seen["status"] = message["status"]
        elif message["type"] == "http.response.body" and message.get("body"):
            # The client has the token from here on. Is its user there?
            user_id = json.loads(message["body"])["user"]["id"]
            seen["committed"] = await _exists(user_id)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/v1/auth/demo",
        "raw_path": b"/api/v1/auth/demo",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"test")],
        "client": ("127.0.0.1", 1234),
        "server": ("test", 80),
    }
    await app(scope, receive, send)

    assert seen["status"] == 201
    assert seen["committed"] is True


@pytest.mark.asyncio
async def test_a_commit_that_fails_is_an_error_not_a_success(monkeypatch) -> None:
    """If the save fails, the client must not be told it worked."""
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.main import app

    async def broken(self) -> None:
        raise RuntimeError("database went away")

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {
            "email": f"user-{uuid.uuid4().hex[:10]}@example.com",
            "password": "Sup3rSecret!",
            "first_name": "Test",
            "last_name": "User",
        }
        monkeypatch.setattr(AsyncSession, "commit", broken)
        resp = await client.post("/api/v1/auth/signup", json=payload)
        monkeypatch.undo()

    assert resp.status_code == 500
    async with async_session_factory() as session:
        found = await session.execute(select(User.id).where(User.email == payload["email"]))
        assert found.scalar_one_or_none() is None


def _toy_app():
    """A small app with the real session dependency and middleware, and
    routes that write a category and then end in different ways."""
    from fastapi import Depends, FastAPI, HTTPException
    from fastapi.responses import JSONResponse, StreamingResponse
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.core.database import CommitBeforeResponse, get_session
    from app.models.category import Category

    toy = FastAPI()
    toy.add_middleware(CommitBeforeResponse)

    def write(session: AsyncSession, name: str) -> None:
        session.add(Category(name=name, user_id=None))

    @toy.post("/ok/{name}", status_code=201)
    async def ok(name: str, session: AsyncSession = Depends(get_session)) -> dict:
        write(session, name)
        return {"saved": name}

    @toy.post("/raises/{name}")
    async def raises(name: str, session: AsyncSession = Depends(get_session)) -> dict:
        write(session, name)
        await session.flush()
        raise HTTPException(status_code=409, detail="refused")

    @toy.post("/returns-error/{name}")
    async def returns_error(
        name: str, session: AsyncSession = Depends(get_session)
    ) -> JSONResponse:
        write(session, name)
        await session.flush()
        return JSONResponse(status_code=409, content={"detail": "refused"})

    @toy.post("/two/{name}", status_code=201)
    async def two(
        name: str,
        first: AsyncSession = Depends(get_session),
        second: AsyncSession = Depends(get_session, use_cache=False),
    ) -> dict:
        write(first, f"{name}-1")
        write(second, f"{name}-2")
        return {"sessions": 1 if first is second else 2}

    @toy.post("/stream/{name}")
    async def stream(name: str, session: AsyncSession = Depends(get_session)) -> StreamingResponse:
        write(session, f"{name}-before")

        async def body():
            yield b"one "
            write(session, f"{name}-during")
            yield b"two"

        return StreamingResponse(body(), media_type="text/plain")

    return toy


async def _saved(prefix: str) -> list[str]:
    from app.models.category import Category

    async with async_session_factory() as session:
        rows = await session.execute(
            select(Category.name).where(Category.name.startswith(prefix)).order_by(Category.name)
        )
        return list(rows.scalars().all())


async def _post(app, path: str) -> tuple[int, dict[str, list[str]]]:
    """POST to ``path`` and note, as each part of the response goes out,
    which rows are already in the database."""
    prefix = path.rsplit("/", 1)[1]
    seen: dict[str, list[str]] = {}
    status = 0

    receive = _request_then_silence()

    async def send(message: dict) -> None:
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
            seen["at_start"] = await _saved(prefix)
        elif message["type"] == "http.response.body" and not message.get("more_body"):
            seen["at_end"] = await _saved(prefix)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"test")],
        "client": ("127.0.0.1", 1234),
        "server": ("test", 80),
    }
    await app(scope, receive, send)
    seen["after"] = await _saved(prefix)
    return status, seen


@pytest.mark.asyncio
async def test_a_write_is_there_before_the_first_byte() -> None:
    name = f"ok{uuid.uuid4().hex[:8]}"

    status, seen = await _post(_toy_app(), f"/ok/{name}")

    assert status == 201
    assert seen["at_start"] == [name]


@pytest.mark.asyncio
async def test_a_refused_request_saves_nothing_however_it_is_refused() -> None:
    """Raised or returned, an error response rolls its writes back; none
    is ever visible, during the response or after it."""
    app = _toy_app()
    for route in ("raises", "returns-error"):
        name = f"no{uuid.uuid4().hex[:8]}"

        status, seen = await _post(app, f"/{route}/{name}")

        assert status == 409, route
        assert seen == {"at_start": [], "at_end": [], "after": []}, route


@pytest.mark.asyncio
async def test_every_session_of_a_request_is_committed_first() -> None:
    name = f"two{uuid.uuid4().hex[:8]}"

    status, seen = await _post(_toy_app(), f"/two/{name}")

    assert status == 201
    assert seen["at_start"] == [f"{name}-1", f"{name}-2"]


@pytest.mark.asyncio
async def test_a_stream_saves_what_it_wrote_before_and_while_streaming() -> None:
    name = f"st{uuid.uuid4().hex[:8]}"

    status, seen = await _post(_toy_app(), f"/stream/{name}")

    assert status == 200
    assert seen["at_start"] == [f"{name}-before"]
    assert seen["after"] == [f"{name}-before", f"{name}-during"]
