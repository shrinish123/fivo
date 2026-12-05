"""Tests for the voice command flow: transcribe -> parse -> create transaction."""

from __future__ import annotations

import io
import uuid

import pytest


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


async def _voice_command(client, *, audio: bytes | None = None, text: str | None = None) -> dict:
    """Run the new parse → commit flow end-to-end.

    POSTs audio (or text) to /voice/command/parse. If a draft comes back,
    POSTs it to /voice/commit. Returns a dict that mirrors the old single-
    endpoint shape — {intent, draft, transcript, currency, error,
    transaction, recurring} — so test assertions stay readable.

    If parse returns no draft (unknown intent, error, etc.), transaction
    is None and commit is skipped.
    """
    if audio is not None:
        files = {"audio": ("a.wav", io.BytesIO(audio), "audio/wav")}
        parse_resp = await client.post("/api/v1/voice/command/parse", files=files)
    else:
        parse_resp = await client.post("/api/v1/voice/command/parse", data={"transcript": text})

    assert parse_resp.status_code == 200, parse_resp.text
    parsed = parse_resp.json()

    out = {
        "intent": parsed["intent"],
        "draft": parsed.get("draft"),
        "transcript": parsed.get("transcript"),
        "currency": parsed.get("currency"),
        "error": parsed.get("error"),
        "confidence": parsed.get("confidence"),
        "agent_session_id": parsed.get("agent_session_id"),
        "transaction": None,
        "recurring": None,
    }

    if parsed.get("draft") is not None:
        commit_resp = await client.post("/api/v1/voice/commit", json={"draft": parsed["draft"]})
        assert commit_resp.status_code == 201, (
            f"commit failed: {commit_resp.status_code} {commit_resp.text}"
        )
        committed = commit_resp.json()
        out["transaction"] = committed["transaction"]
        out["recurring"] = committed.get("recurring")

    return out


def test_heuristic_handles_of_and_on_prepositions():
    """Bug fix: "1500 of dinner" used to land as merchant='Voice entry'
    because the regex only matched for/at/to/from."""
    from app.services.voice_command_service import _heuristic_parse

    res = _heuristic_parse("1500 of dinner")
    assert res["intent"] == "add_transaction"
    assert res["amount"] == 1500.0
    assert res["merchant"] == "Dinner"

    res = _heuristic_parse("spent 50 on coffee")
    assert res["amount"] == 50.0
    assert res["merchant"] == "Coffee"


def test_heuristic_falls_back_to_first_content_word():
    """Bare 'dinner 1500' has no preposition — pick the first non-stopword."""
    from app.services.voice_command_service import _heuristic_parse

    res = _heuristic_parse("dinner 1500")
    assert res["merchant"] == "Dinner"


def test_heuristic_parser_handles_canonical_phrasings():
    """Parser extracts amount + merchant + type. Currency words are
    intentionally ignored — see voice_command_service docstring."""
    from app.services.voice_command_service import _heuristic_parse

    res = _heuristic_parse("add 432 rupees for dominos")
    assert res["intent"] == "add_transaction"
    assert res["amount"] == 432.0
    # Currency is no longer detected — single-currency mode for now
    assert "currency" not in res
    assert res["merchant"] == "Dominos"
    assert res["transaction_type"] == "expense"

    res = _heuristic_parse("salary credit 50000 INR")
    assert res["intent"] == "add_transaction"
    assert res["amount"] == 50000.0
    assert res["transaction_type"] == "income"


async def test_command_uses_category_hint_when_llm_returns_null_merchant(auth_client, monkeypatch):
    """Real-world bug: user said '1500 of dinner', LLM correctly returned
    merchant=null (it's an activity not a vendor) + category_hint='Food'.
    Service must NOT store the txn as 'Voice entry' — it should use the
    category hint (or the heuristic re-parse) as the merchant label."""
    from app.services import ai_service, voice_service

    async def fake_transcribe(audio_bytes, *, filename, content_type, language=None, **_):
        return {"text": "1500 of dinner", "language": "en"}

    async def fake_complete_json(messages, *, system, model=None, temperature=0.4, **_):
        return {
            "intent": "add_transaction",
            "amount": 1500,
            "merchant": None,  # LLM couldn't infer a vendor
            "transaction_type": "expense",
            "category_hint": "Food",
            "note": "1500 of dinner",
        }

    monkeypatch.setattr(voice_service.ai_service, "transcribe_audio", fake_transcribe)
    monkeypatch.setattr(ai_service, "complete_json", fake_complete_json)
    monkeypatch.setattr(ai_service.settings, "groq_api_key", "fake-key")

    client, _ = auth_client
    body = await _voice_command(client, audio=_wav())
    assert body["transaction"] is not None
    # Either "Food" (category_hint) or "Dinner" (heuristic re-parse) — both
    # are infinitely better than "Voice entry".
    merchant = body["transaction"]["merchant_name"]
    assert merchant != "Voice entry"
    assert merchant in {"Food", "Dinner"}


async def test_command_creates_transaction_from_voice(auth_client, monkeypatch):
    """Round-trip: post audio → transcript injected → command parsed →
    transaction persisted and visible in /transactions."""
    from app.services import ai_service, voice_service

    # Force Whisper stub to return a deterministic transcript we know how to parse
    async def fake_transcribe(audio_bytes, *, filename, content_type, language=None, **_):
        return {
            "text": "add 432 rupees for Dominos",
            "language": "en",
            "duration": 2,
        }

    monkeypatch.setattr(voice_service.ai_service, "transcribe_audio", fake_transcribe)

    # Empty Groq key → LLM intent path bypassed → heuristic parser used
    monkeypatch.setattr(ai_service.settings, "groq_api_key", "")

    client, _ = auth_client
    # Seed a primary account, otherwise the command can't find one to attach to
    acc = (
        await client.post(
            "/api/v1/accounts",
            json={
                "name": "Primary",
                "account_type": "bank",
                "currency": "INR",
                "balance": "0",
                "is_primary": True,
            },
        )
    ).json()

    body = await _voice_command(client, audio=_wav())

    assert body["intent"] == "add_transaction"
    assert body["transaction"] is not None
    assert float(body["transaction"]["amount"]) == 432.0
    assert body["transaction"]["merchant_name"] == "Dominos"
    assert body["transaction"]["transaction_type"] == "expense"
    assert body["transaction"]["account_id"] == acc["id"]

    # The transaction must be visible on the standard /transactions list
    listed = (await client.get("/api/v1/transactions")).json()
    flat = [t for g in listed["groups"] for t in g["transactions"]]
    assert any(t["id"] == body["transaction"]["id"] for t in flat)


async def test_command_quantizes_high_precision_amount(auth_client, monkeypatch):
    """Real-world failure: Whisper transcribed a salary as '235,439', the LLM
    returned amount=235439.4391, and TransactionCreate's max-2-decimal rule
    blew up with a 500. The service should round to 2 decimals."""
    from app.services import ai_service, voice_service

    async def fake_transcribe(audio_bytes, *, filename, content_type, language=None, **_):
        return {"text": "235439 in salary", "language": "en"}

    async def fake_complete_json(messages, *, system, model=None, temperature=0.4, **_):
        return {
            "intent": "add_transaction",
            "amount": 235439.4391,
            "merchant": "Salary",
            "transaction_type": "income",
            "category_hint": "Salary",
            "note": "salary credit",
        }

    monkeypatch.setattr(voice_service.ai_service, "transcribe_audio", fake_transcribe)
    monkeypatch.setattr(ai_service, "complete_json", fake_complete_json)
    monkeypatch.setattr(ai_service.settings, "groq_api_key", "fake-key-to-skip-stub")

    client, _ = auth_client
    body = await _voice_command(client, audio=_wav())
    assert body["transaction"] is not None
    # Rounded to 2 decimal places (banker's rounding handled by ROUND_HALF_UP)
    assert float(body["transaction"]["amount"]) == 235439.44


async def test_command_unknown_intent_does_not_create_transaction(auth_client, monkeypatch):
    from app.services import ai_service, voice_service

    async def fake_transcribe(audio_bytes, *, filename, content_type, language=None, **_):
        return {"text": "hello fivo how are you", "language": "en"}

    monkeypatch.setattr(voice_service.ai_service, "transcribe_audio", fake_transcribe)
    monkeypatch.setattr(ai_service.settings, "groq_api_key", "")

    client, _ = auth_client
    body = await _voice_command(client, audio=_wav())
    # P7 hybrid voice routing: non-add intents are handed off to the
    # agent. No draft is built and no transaction is created.
    assert body["intent"] == "agent_handoff"
    assert body["transaction"] is None
    assert body["draft"] is None
    # The handoff includes an agent session id the modal can route into.
    assert body.get("agent_session_id")

    listed = (await client.get("/api/v1/transactions")).json()
    flat = [t for g in listed["groups"] for t in g["transactions"]]
    assert flat == []


async def test_command_without_active_account_returns_error(auth_client, monkeypatch):
    """If a user has deactivated every account, voice command should return
    a clean error, not a 500."""
    from sqlalchemy import update

    from app.core.database import async_session_factory
    from app.models.account import Account
    from app.services import ai_service, voice_service

    async def fake_transcribe(audio_bytes, *, filename, content_type, language=None, **_):
        return {"text": "spent 50 dollars at Starbucks", "language": "en"}

    monkeypatch.setattr(voice_service.ai_service, "transcribe_audio", fake_transcribe)
    monkeypatch.setattr(ai_service.settings, "groq_api_key", "")

    client, user = auth_client
    async with async_session_factory() as session:
        await session.execute(
            update(Account).where(Account.user_id == uuid.UUID(user["id"])).values(is_active=False)
        )
        await session.commit()

    body = await _voice_command(client, audio=_wav())
    assert body["intent"] == "add_transaction"
    assert body["transaction"] is None
    assert body["error"]


async def test_parse_then_commit_with_recurrence_produces_exactly_one_txn(
    auth_client, monkeypatch
):
    """Regression for the duplicate bug fixed by the parse → commit split.

    Old flow: voice immediately wrote a one-off txn at parse time. If the
    user toggled Recurring on in the modal, the SAVE created the rule
    (which materialized again on the next /transactions read), producing
    two transactions for today — one with the recurring badge, one without.

    New flow: parse writes nothing. Commit writes the rule, which inline-
    materializes today's first occurrence. The transaction returned IS
    the rule's first occurrence (linked, carries the badge). There must
    be exactly one Netflix transaction in the list.
    """
    from app.services import ai_service, voice_service

    async def fake_transcribe(audio_bytes, *, filename, content_type, language=None, **_):
        return {"text": "monthly Netflix 199", "language": "en"}

    async def fake_complete_json(messages, *, system, model=None, temperature=0.4, **_):
        return {
            "intent": "add_transaction",
            "amount": 199,
            "merchant": "Netflix",
            "transaction_type": "expense",
            "category_hint": "Subscriptions",
            "note": "monthly Netflix 199",
            "recurrence": {"frequency": "monthly", "interval": 1},
        }

    monkeypatch.setattr(voice_service.ai_service, "transcribe_audio", fake_transcribe)
    monkeypatch.setattr(ai_service, "complete_json", fake_complete_json)
    monkeypatch.setattr(ai_service.settings, "groq_api_key", "fake-key")

    client, _ = auth_client
    await client.post(
        "/api/v1/accounts",
        json={
            "name": "Primary",
            "account_type": "bank",
            "currency": "INR",
            "balance": "0",
            "is_primary": True,
        },
    )

    body = await _voice_command(client, audio=_wav())
    assert body["intent"] == "add_transaction"
    assert body["transaction"] is not None
    assert body["recurring"] is not None
    assert body["transaction"]["recurring_transaction_id"] == body["recurring"]["id"]

    # Exactly ONE Netflix row in the list — no duplicate from materialize_due.
    listed = (await client.get("/api/v1/transactions")).json()
    rows = [
        t
        for g in listed["groups"]
        for t in g["transactions"]
        if t["merchant_name"].lower() == "netflix"
    ]
    assert len(rows) == 1, f"recurring voice command must yield exactly 1 txn, got {len(rows)}"
