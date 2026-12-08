"""A response goes out only after what it reports is committed.

FastAPI closes a request's dependencies after the response has been sent,
so the session's commit used to land a moment after the client had its
201. A client that read straight back could find nothing there: the demo
sign-in returned a token whose user did not exist yet.
"""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select

from app.core.database import async_session_factory
from app.models.user import User


async def _exists(user_id: str) -> bool:
    async with async_session_factory() as session:
        found = await session.execute(select(User.id).where(User.id == uuid.UUID(user_id)))
        return found.scalar_one_or_none() is not None


@pytest.mark.asyncio
async def test_the_account_exists_by_the_time_its_token_is_sent() -> None:
    from app.main import app

    seen: dict = {}

    async def receive() -> dict:
        return {"type": "http.request", "body": b"", "more_body": False}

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


@pytest.mark.asyncio
async def test_a_refused_request_saves_nothing(auth_client) -> None:
    """A 4xx is not committed: signing up twice with one email leaves one account."""
    client, user = auth_client

    again = await client.post(
        "/api/v1/auth/signup",
        json={
            "email": user["email"],
            "password": "Sup3rSecret!",
            "first_name": "Test",
            "last_name": "User",
        },
    )

    assert again.status_code == 409
    async with async_session_factory() as session:
        rows = await session.execute(select(User.id).where(User.email == user["email"]))
        assert len(rows.scalars().all()) == 1
