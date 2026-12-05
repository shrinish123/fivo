"""Tests for the voice router: transcribe, list, isolation."""

from __future__ import annotations

import io

import pytest

from app.config import settings


def _fake_wav() -> bytes:
    """Minimal RIFF/WAVE header + a couple of silent PCM samples. Enough for
    Whisper, irrelevant to the stub path."""
    riff = b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"
    riff += b"\x40\x1f\x00\x00\x80\x3e\x00\x00\x02\x00\x10\x00"
    riff += b"data\x00\x00\x00\x00"
    return riff


@pytest.fixture(autouse=True)
def _stub_storage(monkeypatch):
    """Don't hit MinIO from inside tests. Return a fake URL."""
    from app.core import storage

    async def fake_upload(key: str, data: bytes, content_type: str) -> str:
        return f"memory://{key}"

    async def fake_ensure() -> None:
        return None

    monkeypatch.setattr(storage, "upload_bytes", fake_upload)
    monkeypatch.setattr(storage, "ensure_bucket", fake_ensure)


@pytest.mark.skipif(
    settings.gateway_enabled,
    reason="Old Groq client only; the gateway's retry is in test_gateway.py",
)
async def test_transcribe_retries_once_on_connect_error_then_succeeds(auth_client, monkeypatch):
    """The real DNS hiccup we hit: Groq Whisper failed with httpx.ConnectError
    on the first attempt. The service should retry once and succeed."""
    import httpx

    from app.services import ai_service

    # Force the live API path (not the stub) so the retry logic runs
    monkeypatch.setattr(ai_service.settings, "groq_api_key", "fake-key")

    calls = {"n": 0}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"text": "hello", "language": "en", "duration": 1}

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *_a, **_kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise httpx.ConnectError("transient DNS hiccup")
            return FakeResponse()

    monkeypatch.setattr(ai_service.httpx, "AsyncClient", FakeClient)

    client, _ = auth_client
    files = {"audio": ("a.wav", io.BytesIO(_fake_wav()), "audio/wav")}
    resp = await client.post("/api/v1/voice/transcribe", files=files)
    assert resp.status_code == 201, resp.text
    assert resp.json()["transcript"] == "hello"
    assert calls["n"] == 2, "should have retried exactly once"


async def test_transcribe_returns_503_when_groq_unreachable(auth_client, monkeypatch):
    """Both attempts fail → user-visible 503 with a clear message, not a
    raw 500 from an uncaught httpx exception."""
    import httpx

    from app.services import ai_service

    monkeypatch.setattr(ai_service.settings, "groq_api_key", "fake-key")

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *_a, **_kw):
            raise httpx.ConnectError("no address associated with hostname")

    monkeypatch.setattr(ai_service.httpx, "AsyncClient", FakeClient)

    client, _ = auth_client
    files = {"audio": ("a.wav", io.BytesIO(_fake_wav()), "audio/wav")}
    resp = await client.post("/api/v1/voice/transcribe", files=files)
    assert resp.status_code == 503, resp.text
    body = resp.json()
    assert body["detail"]["code"] == "TRANSCRIPTION_UNAVAILABLE"
    assert "temporarily unavailable" in body["detail"]["message"]


async def test_command_parse_returns_503_when_transcription_fails(auth_client, monkeypatch):
    """Same shape on /voice/command/parse — broken transcription should
    surface as 503, not 500."""
    import httpx

    from app.services import ai_service

    monkeypatch.setattr(ai_service.settings, "groq_api_key", "fake-key")

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *_a, **_kw):
            raise httpx.ConnectError("unreachable")

    monkeypatch.setattr(ai_service.httpx, "AsyncClient", FakeClient)

    client, _ = auth_client
    files = {"audio": ("a.wav", io.BytesIO(_fake_wav()), "audio/wav")}
    resp = await client.post("/api/v1/voice/command/parse", files=files)
    assert resp.status_code == 503
    assert resp.json()["detail"]["code"] == "TRANSCRIPTION_UNAVAILABLE"


async def test_transcribe_requires_auth(client):
    files = {"audio": ("a.wav", io.BytesIO(_fake_wav()), "audio/wav")}
    resp = await client.post("/api/v1/voice/transcribe", files=files)
    assert resp.status_code in (401, 422)


async def test_transcribe_stub_persists_record(auth_client):
    client, _ = auth_client
    files = {"audio": ("a.wav", io.BytesIO(_fake_wav()), "audio/wav")}
    resp = await client.post("/api/v1/voice/transcribe", files=files)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "processed"
    assert body["transcript"].startswith("[dev-stub]")
    assert body["audio_url"] and body["audio_url"].startswith("memory://voice/")

    listed = await client.get("/api/v1/voice/records")
    assert listed.status_code == 200
    records = listed.json()["records"]
    assert len(records) == 1
    assert records[0]["id"] == body["id"]


async def test_transcribe_rejects_empty_upload(auth_client):
    client, _ = auth_client
    files = {"audio": ("empty.wav", io.BytesIO(b""), "audio/wav")}
    resp = await client.post("/api/v1/voice/transcribe", files=files)
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert "Empty" in detail.get("message", "")


async def test_voice_records_isolated_per_user(auth_client, make_user):
    client_a, _ = auth_client
    files = {"audio": ("a.wav", io.BytesIO(_fake_wav()), "audio/wav")}
    await client_a.post("/api/v1/voice/transcribe", files=files)

    token_b, _ = await make_user()
    resp = await client_a.get(
        "/api/v1/voice/records",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp.status_code == 200
    assert resp.json()["records"] == []
