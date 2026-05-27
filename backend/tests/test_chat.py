"""Tests for the chat router: sessions, messages, SSE streaming, isolation."""

from __future__ import annotations

import json
import uuid


async def test_create_session_requires_auth(client):
    resp = await client.post("/api/v1/chat/sessions", json={})
    assert resp.status_code in (401, 422)


async def test_create_and_list_sessions(auth_client):
    client, _ = auth_client

    create = await client.post(
        "/api/v1/chat/sessions", json={"title": "Coffee budget"}
    )
    assert create.status_code == 201, create.text
    created = create.json()
    assert created["title"] == "Coffee budget"
    assert uuid.UUID(created["id"])

    listing = await client.get("/api/v1/chat/sessions")
    assert listing.status_code == 200
    sessions = listing.json()
    assert len(sessions) == 1
    assert sessions[0]["id"] == created["id"]


async def test_post_message_and_list(auth_client):
    client, _ = auth_client

    session = (
        await client.post("/api/v1/chat/sessions", json={})
    ).json()
    sid = session["id"]

    posted = await client.post(
        f"/api/v1/chat/sessions/{sid}/messages",
        json={"content": "How much did I spend on coffee?"},
    )
    assert posted.status_code == 201, posted.text
    msg = posted.json()
    assert msg["role"] == "user"
    assert msg["content"] == "How much did I spend on coffee?"

    listed = await client.get(f"/api/v1/chat/sessions/{sid}/messages")
    assert listed.status_code == 200
    body = listed.json()
    assert body["session_id"] == sid
    assert len(body["messages"]) == 1


async def test_send_message_streams_deltas(auth_client):
    """Stub ai_service yields deterministic chunks; verify SSE delta+done."""
    client, _ = auth_client
    sid = (await client.post("/api/v1/chat/sessions", json={})).json()["id"]
    await client.post(
        f"/api/v1/chat/sessions/{sid}/messages",
        json={"content": "Hello"},
    )

    deltas: list[str] = []
    done_payload: dict | None = None
    async with client.stream(
        "POST", f"/api/v1/chat/sessions/{sid}/stream"
    ) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        event_name: str | None = None
        async for line in resp.aiter_lines():
            if line.startswith("event:"):
                event_name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data = json.loads(line.removeprefix("data:").strip())
                if event_name == "delta":
                    deltas.append(data["text"])
                elif event_name == "done":
                    done_payload = data

    assert deltas, "expected at least one delta event"
    full = "".join(deltas)
    assert "Hello" in full, f"stub should echo user message; got: {full!r}"
    assert done_payload is not None
    assert uuid.UUID(done_payload["message_id"])

    listed = await client.get(f"/api/v1/chat/sessions/{sid}/messages")
    msgs = listed.json()["messages"]
    assert len(msgs) == 2
    assert msgs[1]["role"] == "assistant"
    assert msgs[1]["content"].strip()


async def test_cross_user_isolation(auth_client, make_user):
    client_a, _ = auth_client
    session = (await client_a.post("/api/v1/chat/sessions", json={})).json()
    sid = session["id"]

    token_b, _ = await make_user()
    resp = await client_a.get(
        f"/api/v1/chat/sessions/{sid}/messages",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp.status_code == 404


async def test_session_not_found(auth_client):
    client, _ = auth_client
    missing = uuid.uuid4()
    resp = await client.get(f"/api/v1/chat/sessions/{missing}/messages")
    assert resp.status_code == 404
