import json
from collections.abc import AsyncIterator, Sequence

import httpx

from app.config import settings

SYSTEM_PROMPT = (
    "You are Fivo, a concise voice-first personal-finance assistant. "
    "Answer in 1-3 short sentences unless asked for detail. "
    "When unsure, say so plainly."
)


class AIServiceError(Exception):
    pass


async def stream_chat(
    messages: Sequence[dict[str, str]],
    *,
    system: str = SYSTEM_PROMPT,
    model: str | None = None,
) -> AsyncIterator[str]:
    """Stream assistant text deltas from Groq (OpenAI-compatible) chat completions.

    `messages` is a list of {"role": "user"|"assistant", "content": "..."}.
    Yields plain text chunks. When `groq_api_key` is unset, yields a deterministic
    stub so local dev and tests work without network access.
    """
    if not settings.groq_api_key:
        last_user = next(
            (m["content"] for m in reversed(messages) if m.get("role") == "user"),
            "",
        )
        stub = f"[dev-stub] You asked: {last_user}"
        for chunk in _chunk(stub, size=16):
            yield chunk
        return

    payload = {
        "model": model or settings.groq_chat_model,
        "stream": True,
        "messages": [{"role": "system", "content": system}, *messages],
    }
    headers = {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }

    timeout = httpx.Timeout(connect=10.0, read=120.0, write=10.0, pool=10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        async with client.stream(
            "POST",
            f"{settings.groq_base_url}/chat/completions",
            json=payload,
            headers=headers,
        ) as resp:
            if resp.status_code >= 400:
                body = await resp.aread()
                raise AIServiceError(
                    f"groq upstream {resp.status_code}: {body.decode(errors='replace')[:500]}"
                )
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data = line[len("data:"):].strip()
                if data == "[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except json.JSONDecodeError:
                    continue
                for choice in obj.get("choices", []):
                    delta = choice.get("delta", {})
                    text = delta.get("content")
                    if text:
                        yield text


def _chunk(s: str, *, size: int) -> list[str]:
    return [s[i : i + size] for i in range(0, len(s), size)] or [""]


async def complete_json(
    messages: Sequence[dict[str, str]],
    *,
    system: str,
    model: str | None = None,
    temperature: float = 0.4,
) -> dict | list:
    """Run a non-streaming Groq completion and parse the response as JSON.

    Caller is responsible for crafting prompts that ask the model to return
    valid JSON. When `groq_api_key` is unset, returns an empty dict.
    """
    if not settings.groq_api_key:
        return {}

    payload = {
        "model": model or settings.groq_chat_model,
        "stream": False,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, *messages],
    }
    headers = {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }

    timeout = httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(
            f"{settings.groq_base_url}/chat/completions",
            json=payload,
            headers=headers,
        )
        if resp.status_code >= 400:
            raise AIServiceError(
                f"groq json {resp.status_code}: {resp.text[:500]}"
            )
        body = resp.json()
        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError):
            raise AIServiceError("Unexpected response shape from groq") from None
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise AIServiceError(
                f"groq returned non-JSON content: {content[:200]}"
            ) from exc


async def transcribe_audio(
    audio_bytes: bytes,
    *,
    filename: str = "audio.webm",
    content_type: str = "audio/webm",
    language: str | None = None,
    model: str | None = None,
) -> dict[str, object]:
    """Transcribe audio via Groq Whisper (OpenAI-compatible).

    Returns a dict with at least `text`. When `groq_api_key` is empty, returns a
    deterministic stub so local dev and tests work offline.
    """
    if not settings.groq_api_key:
        return {
            "text": f"[dev-stub] transcribed {len(audio_bytes)} bytes",
            "language": language or "en",
            "duration": None,
        }

    headers = {"Authorization": f"Bearer {settings.groq_api_key}"}
    data = {"model": model or settings.groq_whisper_model, "response_format": "json"}
    if language:
        data["language"] = language

    files = {"file": (filename, audio_bytes, content_type)}

    timeout = httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=10.0)
    url = f"{settings.groq_base_url}/audio/transcriptions"

    # One inline retry on transient connect/read failures — Groq's CDN
    # occasionally hiccups with DNS or sub-second resets and a single
    # immediate retry recovers without involving the user.
    last_exc: Exception | None = None
    for _ in range(2):
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(
                    url, headers=headers, data=data, files=files
                )
                if resp.status_code >= 400:
                    raise AIServiceError(
                        f"groq whisper {resp.status_code}: {resp.text[:500]}"
                    )
                body = resp.json()
                return {
                    "text": body.get("text", ""),
                    "language": body.get("language"),
                    "duration": body.get("duration"),
                }
        except (httpx.ConnectError, httpx.ReadError, httpx.WriteError) as exc:
            last_exc = exc
            continue
    raise AIServiceError(
        f"groq whisper unreachable after retries: {type(last_exc).__name__}: {last_exc}"
    ) from last_exc
