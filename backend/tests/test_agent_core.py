"""The agent core on its own, with a made-up surface: settings reach the
gateway, and a turn comes back as typed events (design D2.4)."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

from app.agent import core


async def _prompt(db, turn) -> str:
    return f"PROMPT for {turn.user.first_name}"


TEST_SURFACE = core.Surface(
    name="test_surface",
    route="guard.classify",
    max_rounds=2,
    temperature=0.7,
    prompt=_prompt,
    tools=lambda turn: ["list_categories"],
)


def _script(monkeypatch, rounds: list[Any]) -> list[Any]:
    from app import gateway

    sent: list[Any] = []
    steps = iter(rounds)

    async def fake_stream(req, *, stub_text=None):
        sent.append(req)
        step = next(steps)
        if isinstance(step, Exception):
            raise step
        for event in step:
            yield event
        yield ("done", gateway.Result(target="scripted"))

    monkeypatch.setattr(gateway, "stream", fake_stream)
    return sent


async def _run(user_dict: dict, text: str) -> list[core.Event]:
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession
    from app.models.user import User

    async with async_session_factory() as db:
        user = await db.get(User, uuid.UUID(user_dict["id"]))
        chat = ChatSession(user_id=user.id)
        db.add(chat)
        await db.flush()
        turn = core.Turn(
            user=user,
            text=text,
            history=[{"role": "user", "content": text}],
            session_id=chat.id,
        )
        return [e async for e in core.run_turn(db, TEST_SURFACE, turn)]


@pytest.mark.asyncio
async def test_a_turn_comes_back_as_events_with_the_surface_settings(auth_client, monkeypatch):
    _, user_dict = auth_client
    call = {"id": "c1", "name": "list_categories", "arguments": json.dumps({})}
    sent = _script(monkeypatch, [[("tool_calls", [call])], [("text", "Here they are.")]])

    events = await _run(user_dict, "which categories do I have?")

    assert [type(e) for e in events] == [
        core.ToolStart,
        core.ToolResult,
        core.TextDelta,
        core.TurnDone,
    ]
    done = events[-1]
    assert isinstance(done, core.TurnDone)
    assert done.record.text == "Here they are."
    assert [u["name"] for u in done.record.tool_uses] == ["list_categories"]
    first = sent[0]
    assert (first.route, first.surface, first.temperature) == (
        "guard.classify",
        "test_surface",
        0.7,
    )
    assert first.messages[0] == {"role": "system", "content": "PROMPT for Test"}
    assert {t["function"]["name"] for t in first.tools} == {"list_categories", "search_tools"}


@pytest.mark.asyncio
async def test_no_model_left_ends_the_turn_with_an_error_event(auth_client, monkeypatch):
    from app import gateway

    _, user_dict = auth_client
    _script(monkeypatch, [gateway.RateLimited("busy")])

    events = await _run(user_dict, "hi")

    assert len(events) == 1
    error = events[0]
    assert isinstance(error, core.TurnError)
    assert (error.code, error.retriable) == ("model_rate_limited", True)


@pytest.mark.asyncio
async def test_a_failing_prompt_ends_the_turn_with_an_error_event(auth_client, monkeypatch):
    """Everything inside a turn ends in an event, the surface's prompt
    included, so a surface never sees a raw exception."""

    async def broken_prompt(db, turn) -> str:
        raise RuntimeError("bad timezone")

    surface = core.Surface(
        name="test_surface",
        route="guard.classify",
        max_rounds=1,
        temperature=0.0,
        prompt=broken_prompt,
        tools=lambda turn: [],
    )
    _, user_dict = auth_client
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession
    from app.models.user import User

    async with async_session_factory() as db:
        user = await db.get(User, uuid.UUID(user_dict["id"]))
        chat = ChatSession(user_id=user.id)
        db.add(chat)
        await db.flush()
        turn = core.Turn(user=user, text="hi", history=[], session_id=chat.id)
        events = [e async for e in core.run_turn(db, surface, turn)]

    assert len(events) == 1
    error = events[0]
    assert isinstance(error, core.TurnError)
    assert error.code == "internal"
