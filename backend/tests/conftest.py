"""Pytest fixtures: test Postgres, ASGI client, authed user."""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator

import asyncpg
import pytest_asyncio

# Must set DATABASE_URL BEFORE the app package is imported so the engine
# binds to the test DB rather than the dev DB.
_DEFAULT_TEST_DB_HOST = os.environ.get("TEST_DB_HOST", "localhost")
_DEFAULT_TEST_DB_PORT = os.environ.get("TEST_DB_PORT", "5432")
_DEFAULT_TEST_DB_USER = os.environ.get("TEST_DB_USER", "fivo")
_DEFAULT_TEST_DB_PASS = os.environ.get("TEST_DB_PASS", "fivo")
TEST_DB_NAME = os.environ.get("TEST_DB_NAME", "fivo_test")

TEST_DATABASE_URL = (
    f"postgresql+asyncpg://{_DEFAULT_TEST_DB_USER}:{_DEFAULT_TEST_DB_PASS}"
    f"@{_DEFAULT_TEST_DB_HOST}:{_DEFAULT_TEST_DB_PORT}/{TEST_DB_NAME}"
)

os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-only-for-pytest")
# Force ai_service stub mode unless a test explicitly opts in. Every
# provider key is blanked, so no test reaches a real model, whether the
# call goes through the old Groq client or the model gateway.
for _key in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "CLOUDFLARE_API_TOKEN"):
    os.environ[_key] = ""
os.environ["GATEWAY_STATE"] = "memory"
os.environ.setdefault("XAI_API_KEY", "")


async def _ensure_database() -> None:
    """Create the test database if it doesn't exist yet."""
    conn = await asyncpg.connect(
        host=_DEFAULT_TEST_DB_HOST,
        port=int(_DEFAULT_TEST_DB_PORT),
        user=_DEFAULT_TEST_DB_USER,
        password=_DEFAULT_TEST_DB_PASS,
        database="postgres",
    )
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB_NAME)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{TEST_DB_NAME}"')
    finally:
        await conn.close()


@pytest_asyncio.fixture(autouse=True)
async def _fresh_gateway() -> AsyncIterator[None]:
    """Each test starts with a fresh model gateway (empty health state), so
    one test's failures can't pause a target for the next."""
    from app import gateway

    gateway.set_for_tests(None)
    yield
    gateway.set_for_tests(None)


@pytest_asyncio.fixture(scope="session", loop_scope="session", autouse=True)
async def _initialize_schema() -> AsyncIterator[None]:
    """Per-session: ensure DB exists, recreate schema, seed defaults."""
    await _ensure_database()

    # Import here so DATABASE_URL is already set.
    from sqlalchemy import text

    from app.core.database import Base, async_session_factory, engine
    from app.models import (  # noqa: F401 - register model metadata
        account,
        agent_proposal,
        budget,
        category,
        chat,
        insight,
        recurring,
        transaction,
        user,
        voice_call,
        voice_record,
    )
    from app.services.category_service import seed_default_categories

    async with engine.begin() as conn:
        # Reset the whole schema, not only the tables today's models know:
        # a table left by older code would block dropping the ones it
        # references.
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)

    async with async_session_factory() as session:
        await seed_default_categories(session)
        await session.commit()

    yield

    await engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def _reset_user_data() -> AsyncIterator[None]:
    """After every test: wipe user-owned rows AND re-seed defaults.

    NOTE: TRUNCATE users CASCADE also wipes the categories table (it has an
    FK to users), which includes default categories with user_id=NULL. We
    have to re-seed them after each test to keep the suite self-contained.
    """
    yield
    from app import gateway
    from app.core.database import async_session_factory, engine

    # Work still running in the background must finish before the wipe: a
    # write in flight deadlocks with the TRUNCATE. (Done here, not in
    # another fixture's teardown: this one runs first.) First the jobs: a
    # call's next prompt being prepared, and insights being rewritten
    # after a page load asked for them...
    from app.services import insight_service, voice_llm_service
    from app.services.category_service import seed_default_categories

    await voice_llm_service.settle()
    await insight_service.settle()
    insight_service.forget_recent()
    # ...then the ledger rows, which those jobs' model calls queue too.
    await gateway.flush()
    async with engine.begin() as conn:
        await conn.exec_driver_sql("TRUNCATE TABLE users CASCADE")
    async with async_session_factory() as session:
        await seed_default_categories(session)
        await session.commit()


@pytest_asyncio.fixture
async def client() -> AsyncIterator:
    """Unauthenticated ASGI client."""
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def auth_client(client) -> AsyncIterator[tuple]:
    """ASGI client with a freshly-signed-up user. Yields (client, user_dict)."""
    email = f"user-{uuid.uuid4().hex[:10]}@example.com"
    payload = {
        "email": email,
        "password": "Sup3rSecret!",
        "first_name": "Test",
        "last_name": "User",
    }
    resp = await client.post("/api/v1/auth/signup", json=payload)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    client.headers["Authorization"] = f"Bearer {body['access_token']}"
    yield client, body["user"]


@pytest_asyncio.fixture
async def make_user(client):
    """Factory: signup another user and return (token, user_dict)."""

    async def _factory() -> tuple[str, dict]:
        email = f"user-{uuid.uuid4().hex[:10]}@example.com"
        resp = await client.post(
            "/api/v1/auth/signup",
            json={
                "email": email,
                "password": "Sup3rSecret!",
                "first_name": "Other",
                "last_name": "Tester",
            },
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        return body["access_token"], body["user"]

    return _factory
