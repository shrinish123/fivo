"""What a request costs before it does any work of its own.

Each trip to the database is about 35 ms in production, so a query or a
ping that every request makes for nothing is felt on every screen.
"""

from __future__ import annotations

import time
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import DisconnectionError

from app.core import database
from app.core.database import async_session_factory, engine
from app.models.user import User


class _Statements:
    """The SQL statements run while it is open."""

    def __enter__(self) -> list[str]:
        self.seen: list[str] = []
        event.listen(engine.sync_engine, "before_cursor_execute", self._note)
        return self.seen

    def __exit__(self, *exc: object) -> None:
        event.remove(engine.sync_engine, "before_cursor_execute", self._note)

    def _note(self, conn, cursor, statement, parameters, context, executemany) -> None:
        # (The model-usage ledger writes in the background; not this request's.)
        if "llm_calls" not in statement:
            self.seen.append(" ".join(statement.split()))


@pytest.mark.asyncio
async def test_checking_who_is_asking_costs_one_query(auth_client) -> None:
    """Every signed-in request loads the user. It used to load the user's
    accounts along with it, which nothing reads."""
    client, _user = auth_client

    with _Statements() as seen:
        resp = await client.get("/api/v1/users/me")

    assert resp.status_code == 200
    assert len(seen) == 1, seen
    assert "FROM users" in seen[0]


@pytest.mark.asyncio
async def test_the_accounts_are_still_there_when_asked_for(auth_client) -> None:
    client, _user = auth_client

    accounts = (await client.get("/api/v1/accounts")).json()

    assert [a["is_primary"] for a in accounts] == [True]


def _record(last_used: float | None) -> SimpleNamespace:
    return SimpleNamespace(info={} if last_used is None else {"last_used": last_used})


def test_a_connection_used_moments_ago_is_not_pinged(monkeypatch) -> None:
    pings: list[object] = []
    monkeypatch.setattr(engine.dialect, "do_ping", lambda conn: pings.append(conn) or True)

    database._ping_if_idle("conn", _record(time.monotonic() - 1), None)

    assert pings == []


def test_a_connection_that_sat_idle_is_pinged_before_use(monkeypatch) -> None:
    pings: list[object] = []
    monkeypatch.setattr(engine.dialect, "do_ping", lambda conn: pings.append(conn) or True)
    long_ago = time.monotonic() - database.PING_IF_IDLE_SECONDS - 1

    database._ping_if_idle("idle", _record(long_ago), None)
    database._ping_if_idle("new", _record(None), None)  # never used: not known to be alive

    assert pings == ["idle", "new"]


@pytest.mark.parametrize("failure", ["raises", "says no"])
def test_a_dead_connection_is_dropped_not_handed_to_a_request(monkeypatch, failure) -> None:
    """The pool takes DisconnectionError as "get me another one"."""

    def ping(conn: object) -> bool:
        if failure == "raises":
            raise OSError("connection reset")
        return False

    monkeypatch.setattr(engine.dialect, "do_ping", ping)

    with pytest.raises(DisconnectionError):
        database._ping_if_idle("dead", _record(None), None)


def test_returning_a_connection_notes_when_it_was_last_used() -> None:
    record = _record(None)
    before = time.monotonic()

    database._note_last_use("conn", record)

    assert before <= record.info["last_used"] <= time.monotonic()


@pytest.mark.asyncio
async def test_a_request_after_an_idle_spell_still_works(auth_client, monkeypatch) -> None:
    """End to end with the real pool: every connection looks idle, so each
    checkout pings, and the request is served."""
    monkeypatch.setattr(database, "PING_IF_IDLE_SECONDS", -1.0)
    client, _user = auth_client

    assert (await client.get("/api/v1/users/me")).status_code == 200


@pytest.mark.asyncio
async def test_a_demo_account_does_not_pay_for_a_password_hash(client, monkeypatch) -> None:
    """Hashing is slow on purpose and was most of a demo sign-in's four
    seconds, for a password nobody ever sees. A demo account stores a
    marker that is no hash at all, so nothing is hashed and no password
    matches it."""
    from app.core import security
    from app.services import demo_service

    hashed: list[str] = []
    monkeypatch.setattr(security, "hash_password", lambda p: hashed.append(p) or "x")
    assert not hasattr(demo_service, "hash_password")  # nothing left to call

    first = (await client.post("/api/v1/auth/demo")).json()["user"]
    second = (await client.post("/api/v1/auth/demo")).json()["user"]

    assert hashed == []
    async with async_session_factory() as session:
        rows = await session.execute(
            select(User.password_hash).where(
                User.id.in_([uuid.UUID(first["id"]), uuid.UUID(second["id"])])
            )
        )
        assert set(rows.scalars()) == {security.UNUSABLE_PASSWORD_HASH}
    monkeypatch.undo()
    for guess in ("", "!", "password", security.UNUSABLE_PASSWORD_HASH):
        assert security.verify_password(guess, security.UNUSABLE_PASSWORD_HASH) is False
    # ...including through the sign-in endpoint.
    resp = await client.post("/api/v1/auth/login", json={"email": first["email"], "password": "!"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_reading_a_users_accounts_off_the_user_fails_loudly(auth_client) -> None:
    """They are not loaded with the user. An empty list there would read
    as "no accounts"; an error says to ask the account service."""
    from sqlalchemy.exc import InvalidRequestError

    _client, user = auth_client
    async with async_session_factory() as session:
        loaded = await session.get(User, uuid.UUID(user["id"]))
        with pytest.raises(InvalidRequestError):
            _ = loaded.accounts
