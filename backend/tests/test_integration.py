"""End-to-end user-journey tests.

These tests exist BECAUSE the unit suite missed an obvious integration bug:
voice transcription worked, transaction creation worked, but nothing wired
them together so a "spent 432 rupees at Dominos" voice note never created a
transaction. The unit-suite gap was: every feature was tested in isolation.

The rule for this file: an assertion that the FEATURE WORKED must use a
user-visible API response (e.g. `/transactions`, `/accounts/summary`), never
a direct DB read. If a feature only "works" when you query its internal
service, the user can't see it — so it doesn't work.
"""

from __future__ import annotations

import io
import uuid

import pytest


# ----- helpers -------------------------------------------------------------


def _wav() -> bytes:
    riff = b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"
    riff += b"\x40\x1f\x00\x00\x80\x3e\x00\x00\x02\x00\x10\x00"
    riff += b"data\x00\x00\x00\x00"
    return riff


@pytest.fixture(autouse=True)
def _stub_storage(monkeypatch):
    from app.core import storage

    async def fake_upload(key, data, ct):
        return f"memory://{key}"

    async def fake_ensure():
        return None

    monkeypatch.setattr(storage, "upload_bytes", fake_upload)
    monkeypatch.setattr(storage, "ensure_bucket", fake_ensure)


async def _create_primary_account(client, currency: str = "INR") -> dict:
    resp = await client.post(
        "/api/v1/accounts",
        json={
            "name": "Primary",
            "account_type": "bank",
            "currency": currency,
            "balance": "1000",
            "is_primary": True,
        },
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


async def _mock_voice_transcript(monkeypatch, text: str) -> None:
    """Force the next voice command call to see `text` as the transcript."""
    from app.services import ai_service, voice_service

    async def fake_transcribe(audio_bytes, *, filename, content_type, language=None):
        return {"text": text, "language": "en", "duration": 1}

    monkeypatch.setattr(voice_service.ai_service, "transcribe_audio", fake_transcribe)
    # Force heuristic intent parse (deterministic, no LLM dependency)
    monkeypatch.setattr(ai_service.settings, "groq_api_key", "")


async def _voice_command(client, *, audio: bytes | None = None, text: str | None = None) -> dict:
    """Run the new parse → commit flow end-to-end.

    Wraps both the /voice/command/parse and /voice/commit calls. Returns
    a dict that mirrors the OLD single-endpoint shape:
      {intent, draft, transcript, currency, error, transaction, recurring}
    """
    if audio is not None:
        files = {"audio": ("a.wav", io.BytesIO(audio), "audio/wav")}
        parse_resp = await client.post("/api/v1/voice/command/parse", files=files)
    else:
        parse_resp = await client.post(
            "/api/v1/voice/command/parse", data={"transcript": text}
        )
    assert parse_resp.status_code == 200, parse_resp.text
    parsed = parse_resp.json()

    out = {
        "intent": parsed["intent"],
        "draft": parsed.get("draft"),
        "transcript": parsed.get("transcript"),
        "currency": parsed.get("currency"),
        "error": parsed.get("error"),
        "transaction": None,
        "recurring": None,
    }
    if parsed.get("draft") is not None:
        commit_resp = await client.post(
            "/api/v1/voice/commit", json={"draft": parsed["draft"]}
        )
        assert commit_resp.status_code == 201, commit_resp.text
        committed = commit_resp.json()
        out["transaction"] = committed["transaction"]
        out["recurring"] = committed.get("recurring")
    return out


# ----- the integration tests we should have had from day one ---------------


async def test_voice_note_creates_transaction_visible_to_user(
    auth_client, monkeypatch
):
    """The bug report flow: record a voice note for 432 rupees at Dominos →
    transaction must show up wherever the user looks for it."""
    client, _ = auth_client
    account = await _create_primary_account(client, currency="INR")
    await _mock_voice_transcript(monkeypatch, "spent 432 rupees at Dominos")

    # Act: run parse → commit (same flow the new modal will use)
    body = await _voice_command(client, audio=_wav())
    assert body["intent"] == "add_transaction"
    assert body["transaction"] is not None
    txn_id = body["transaction"]["id"]

    # Assert: visible in the standard /transactions list
    listed = (await client.get("/api/v1/transactions")).json()
    flat = [t for g in listed["groups"] for t in g["transactions"]]
    assert any(t["id"] == txn_id for t in flat), (
        "voice-created transaction must appear in /transactions"
    )
    matched = next(t for t in flat if t["id"] == txn_id)
    assert matched["merchant_name"] == "Dominos"
    assert float(matched["amount"]) == 432.0
    assert matched["transaction_type"] == "expense"
    assert matched["account_id"] == account["id"]

    # Assert: visible in recent transactions (powers the dashboard widget)
    recent = (await client.get("/api/v1/transactions/recent")).json()
    assert any(t["id"] == txn_id for t in recent), (
        "voice-created transaction must appear in dashboard's recent list"
    )

    # Assert: account balance moved by the right amount
    summary = (await client.get("/api/v1/accounts/summary")).json()
    primary = next(a for a in summary["accounts"] if a["id"] == account["id"])
    # opening balance was 1000, expense of 432 → 568
    assert float(primary["balance"]) == pytest.approx(568.0)

    # Assert: analytics aggregates pick it up
    summary_resp = (await client.get("/api/v1/analytics/summary")).json()
    assert summary_resp["expense"] >= 432.0
    assert summary_resp["transaction_count"] >= 1


async def test_voice_command_with_unknown_intent_does_not_silently_create(
    auth_client, monkeypatch
):
    """A non-transactional utterance must NOT create a transaction.
    Catches the inverse bug: over-eager parsing creating random rows."""
    client, _ = auth_client
    await _create_primary_account(client)
    await _mock_voice_transcript(monkeypatch, "what is the weather today")

    body = await _voice_command(client, audio=_wav())
    assert body["transaction"] is None

    listed = (await client.get("/api/v1/transactions")).json()
    flat = [t for g in listed["groups"] for t in g["transactions"]]
    assert flat == [], "unknown intent must not create transactions"


async def test_voice_command_with_no_active_account_returns_useful_error(
    auth_client, monkeypatch
):
    """If a user has deactivated every account, voice command returns a
    helpful error, not a 500."""
    from sqlalchemy import update

    from app.core.database import async_session_factory
    from app.models.account import Account

    client, user = auth_client
    async with async_session_factory() as session:
        await session.execute(
            update(Account)
            .where(Account.user_id == uuid.UUID(user["id"]))
            .values(is_active=False)
        )
        await session.commit()

    await _mock_voice_transcript(monkeypatch, "spent 50 dollars at Starbucks")
    body = await _voice_command(client, audio=_wav())
    assert body["transaction"] is None
    assert body["error"]
    assert "account" in body["error"].lower()


async def test_api_created_transaction_appears_in_all_downstream_surfaces(
    auth_client,
):
    """A transaction created through the standard API must propagate to every
    user-visible surface: list, recent, summary, analytics, RAG."""
    client, _ = auth_client
    account = await _create_primary_account(client, currency="USD")

    resp = await client.post(
        "/api/v1/transactions",
        json={
            "account_id": account["id"],
            "merchant_name": "Whole Foods",
            "amount": 87.50,
            "transaction_type": "expense",
        },
    )
    assert resp.status_code == 201
    txn_id = resp.json()["id"]

    listed = (await client.get("/api/v1/transactions")).json()
    assert any(
        t["id"] == txn_id for g in listed["groups"] for t in g["transactions"]
    )

    recent = (await client.get("/api/v1/transactions/recent")).json()
    assert any(t["id"] == txn_id for t in recent)

    summary = (await client.get("/api/v1/analytics/summary")).json()
    assert summary["expense"] >= 87.50

    # RAG search should also find it — proves the auto-embed integration works
    search = (await client.get(
        "/api/v1/rag/search", params={"q": "whole foods"}
    )).json()
    assert any(h["transaction_id"] == txn_id for h in search["hits"])


async def test_voice_command_makes_chat_assistant_aware(auth_client, monkeypatch):
    """Voice command creates a txn → chat retrieval should surface it as
    context to the assistant. Proves voice → rag → chat is one unbroken loop."""
    from app.services import ai_service

    client, _ = auth_client
    await _create_primary_account(client, currency="INR")
    await _mock_voice_transcript(monkeypatch, "spent 432 rupees at Dominos")

    voice_resp = await _voice_command(client, audio=_wav())
    assert voice_resp["transaction"] is not None

    # Intercept what the chat actually sends to the LLM
    captured: dict[str, str] = {}

    async def fake_stream(messages, *, system=ai_service.SYSTEM_PROMPT, model=None):
        captured["system"] = system
        yield "Confirmed."

    monkeypatch.setattr(ai_service, "stream_chat", fake_stream)

    sid = (await client.post("/api/v1/chat/sessions", json={})).json()["id"]
    await client.post(
        f"/api/v1/chat/sessions/{sid}/messages",
        json={"content": "How much did I spend at Dominos?"},
    )
    async with client.stream(
        "POST", f"/api/v1/chat/sessions/{sid}/stream"
    ) as r:
        async for _ in r.aiter_lines():
            pass

    assert "Dominos" in captured.get("system", ""), (
        "the voice-created transaction must show up as RAG context in chat"
    )


async def test_fresh_user_can_voice_log_without_setting_up_an_account(
    auth_client, monkeypatch
):
    """The exact friction the user hit: brand-new user, no manual setup,
    just says "spent 432 rupees at Dominos" and expects it to land.
    Signup auto-creates a primary 'Cash' account so this works."""
    client, _ = auth_client
    # NOTE: no account creation step. Signup must have given us one.
    await _mock_voice_transcript(monkeypatch, "spent 432 rupees at Dominos")

    body = await _voice_command(client, audio=_wav())
    assert body["intent"] == "add_transaction"
    assert body["error"] is None, (
        f"fresh user with auto-account should never see error: {body['error']}"
    )
    assert body["transaction"] is not None, (
        "voice command on fresh signup must create a transaction"
    )

    # Visible everywhere the user looks
    recent = (await client.get("/api/v1/transactions/recent")).json()
    assert any(t["merchant_name"] == "Dominos" for t in recent)


async def test_account_summary_currency_matches_primary_account(auth_client):
    """Regression for the silent USD bug: get_account_summary used to
    hardcode currency='USD' regardless of the actual account currency, so
    an INR user saw '$' everywhere on the dashboard."""
    from sqlalchemy import update

    from app.core.database import async_session_factory
    from app.models.account import Account

    client, user = auth_client
    async with async_session_factory() as session:
        await session.execute(
            update(Account)
            .where(Account.user_id == uuid.UUID(user["id"]))
            .values(currency="INR")
        )
        await session.commit()

    resp = await client.get("/api/v1/accounts/summary")
    assert resp.status_code == 200
    assert resp.json()["currency"] == "INR"


async def test_signup_creates_default_primary_account(client):
    """Signup must yield a usable account out of the box."""
    import uuid as _uuid
    email = f"acct-{_uuid.uuid4().hex[:8]}@example.com"
    signup = await client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "Sup3rSecret!",
            "first_name": "A",
            "last_name": "U",
        },
    )
    assert signup.status_code == 201
    token = signup.json()["access_token"]
    summary = await client.get(
        "/api/v1/accounts/summary",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert summary.status_code == 200
    body = summary.json()
    assert body["total_accounts"] >= 1
    primary = next((a for a in body["accounts"] if a["is_primary"]), None)
    assert primary is not None, "signup should create a primary account"
    assert primary["is_active"] is True


async def test_signup_login_refresh_full_auth_journey(client):
    """The auth journey is the entry point — any regression here breaks
    every other feature, so it deserves an explicit full-cycle test."""
    email = f"journey-{uuid.uuid4().hex[:8]}@example.com"
    signup = await client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "Sup3rSecret!",
            "first_name": "J",
            "last_name": "T",
        },
    )
    assert signup.status_code == 201
    refresh_token = signup.json()["refresh_token"]

    # Access token from signup should work immediately
    access = signup.json()["access_token"]
    me = await client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {access}"}
    )
    assert me.status_code == 200
    assert me.json()["email"] == email

    # Login with the same credentials yields a fresh token
    login = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": "Sup3rSecret!"}
    )
    assert login.status_code == 200
    assert login.json()["user"]["email"] == email

    # Refresh exchange works
    refreshed = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh_token}
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"]
