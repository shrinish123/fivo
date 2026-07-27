"""Async Groq client with custom retry policy.

The plan locks failover to a single vendor: retry up to 10 times with
exponential backoff (250ms, 500ms, 1s, 2s, 4s, 8s × 5). This module
wraps two raw HTTP calls:

- :func:`complete_json` — non-streaming, ``response_format=json_object``,
  used by the planning loop.
- :func:`stream_chat` — streamed chat completion, used by the reply
  pass.

We DON'T re-use ``services.ai_service`` because that module has its own
retry policy + dev-stub semantics tuned for voice / receipts. The agent
loop has stricter contracts (JSON envelope validation, hallucination
guards) and needs the retry/backoff knob exposed.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class GroqError(Exception):
    """Wraps any non-recoverable Groq failure after the retry stack."""


class GroqQuotaError(GroqError):
    """Raised when Groq returns a 429 whose body says the *daily* (TPD)
    quota is exhausted — not a per-minute throttle. Retrying in-process
    is futile; the daily window has to roll over."""


# Retry delays in seconds. 10 attempts total ≈ 47s wall-clock in the worst
# case before we give up and emit an SSE error event.
_BACKOFF_SCHEDULE: tuple[float, ...] = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 8.0, 8.0, 8.0, 8.0)
_RETRY_STATUS = {429, 500, 502, 503, 504}


def _headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }


async def complete_json(
    messages: Sequence[dict[str, str]],
    *,
    system: str,
    model: str,
    temperature: float = 0.2,
    fallback_model: str | None = None,
) -> str:
    """Run a non-streaming completion and return the raw JSON string.

    Caller decodes + validates with pydantic so we can re-prompt on
    ``ValidationError`` without round-tripping through this function.

    When ``groq_api_key`` is empty (local dev / tests without a key),
    returns a minimal "I can't do anything" envelope so the planning loop
    terminates cleanly.

    ``fallback_model``: if the primary model's daily token quota is hit,
    retry once on a different model. Each Groq model has its own TPD
    bucket, so a quota-locked 70B can fall back to 8B for planning
    without burning a second cap.
    """
    if not settings.groq_api_key:
        return json.dumps(
            {
                "thought": "no groq key in dev",
                "tools": [],
                "proposal": None,
                "step_summary": "",
                "final": True,
            }
        )

    payload = {
        "model": model,
        "stream": False,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, *messages],
    }
    try:
        body = await _post_with_retry("/chat/completions", payload)
    except GroqQuotaError:
        if fallback_model is None:
            raise
        logger.warning(
            "groq TPD exhausted on %s; falling back to %s for planning",
            model,
            fallback_model,
        )
        payload["model"] = fallback_model
        body = await _post_with_retry("/chat/completions", payload)
    try:
        content: str = body["choices"][0]["message"]["content"]
        return content
    except (KeyError, IndexError) as exc:
        raise GroqError(f"unexpected planner response shape: {body!r}") from exc


async def stream_chat(
    messages: Sequence[dict[str, str]],
    *,
    system: str,
    model: str,
    temperature: float = 0.4,
) -> AsyncIterator[str]:
    """Stream the natural-language reply tokens.

    When ``groq_api_key`` is empty, yields a deterministic stub. The
    caller forwards each yielded chunk as a ``text.delta`` SSE event.
    """
    if not settings.groq_api_key:
        last_user = next(
            (m["content"] for m in reversed(messages) if m.get("role") == "user"),
            "",
        )
        for chunk in _chunk(f"[dev-stub] {last_user}", size=16):
            yield chunk
        return

    payload = {
        "model": model,
        "stream": True,
        "temperature": temperature,
        "messages": [{"role": "system", "content": system}, *messages],
    }

    # Streamed calls don't go through _post_with_retry because the body
    # is consumed lazily — a retry would require re-issuing the request
    # before any tokens fired. We do one connect-level retry; the loop's
    # planning calls already absorb the bulk of transient pain.
    timeout = httpx.Timeout(connect=10.0, read=120.0, write=10.0, pool=10.0)
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            async with (
                httpx.AsyncClient(timeout=timeout) as client,
                client.stream(
                    "POST",
                    f"{settings.groq_base_url}/chat/completions",
                    json=payload,
                    headers=_headers(),
                ) as resp,
            ):
                if resp.status_code >= 400:
                    # Read full body once for classification + logging,
                    # but NEVER include it in raised messages: the upstream
                    # body contains org ids, billing URLs, internal model
                    # names, etc. — all of which leak through SSE if we
                    # bubble it. Log it server-side only.
                    body_text = (await resp.aread()).decode(errors="replace")
                    logger.warning(
                        "groq stream %d body: %s",
                        resp.status_code,
                        body_text[:500],
                    )
                    if resp.status_code == 429:
                        if "tokens per day" in body_text:
                            raise GroqQuotaError("groq stream daily token quota exhausted")
                        raise GroqError("groq stream rate-limited (per-minute)")
                    raise GroqError(f"groq stream upstream {resp.status_code}")
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[len("data:") :].strip()
                    if data == "[DONE]":
                        return
                    try:
                        obj = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    for choice in obj.get("choices", []):
                        delta = choice.get("delta", {})
                        text = delta.get("content")
                        if text:
                            yield text
                return
        except (httpx.ConnectError, httpx.ReadError) as exc:
            last_exc = exc
            if attempt == 0:
                await asyncio.sleep(0.5)
                continue
            raise GroqError(f"groq stream unreachable: {type(exc).__name__}: {exc}") from exc
    if last_exc is not None:
        raise GroqError(str(last_exc)) from last_exc


async def _post_with_retry(
    path: str, payload: dict[str, Any], *, max_attempts: int = 10
) -> dict[str, Any]:
    """POST with the 10-attempt exponential-backoff stack."""
    timeout = httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0)
    last_exc: Exception | None = None
    for attempt in range(max_attempts):
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(
                    f"{settings.groq_base_url}{path}",
                    json=payload,
                    headers=_headers(),
                )
            if resp.status_code in _RETRY_STATUS:
                # Differentiate "tokens per day" 429s from per-minute
                # throttles. TPD won't recover until the daily window
                # rolls over — burning 47s of in-process retries is pure
                # waste, so bail immediately and let the caller decide
                # (e.g. fall back to a different model with its own TPD
                # bucket, or surface a clear error to the user).
                if resp.status_code == 429 and "tokens per day" in resp.text:
                    raise GroqQuotaError(
                        f"groq daily token quota exhausted on {path}: {resp.text[:300]}"
                    )
                logger.warning(
                    "groq %s retriable %d (attempt %d/%d)",
                    path,
                    resp.status_code,
                    attempt + 1,
                    max_attempts,
                )
                last_exc = GroqError(f"groq {resp.status_code}: {resp.text[:200]}")
            elif resp.status_code >= 400:
                # 4xx (non-429) is a contract bug — don't retry.
                raise GroqError(f"groq {resp.status_code}: {resp.text[:500]}")
            else:
                parsed: dict[str, Any] = resp.json()
                return parsed
        except (httpx.ConnectError, httpx.ReadError, httpx.WriteError) as exc:
            logger.warning(
                "groq %s connect failure (attempt %d/%d): %s",
                path,
                attempt + 1,
                max_attempts,
                exc,
            )
            last_exc = exc

        if attempt + 1 < max_attempts:
            await asyncio.sleep(_BACKOFF_SCHEDULE[attempt])
    raise GroqError(f"groq {path} failed after {max_attempts} attempts: {last_exc}") from last_exc


def _chunk(s: str, *, size: int) -> list[str]:
    return [s[i : i + size] for i in range(0, len(s), size)] or [""]
