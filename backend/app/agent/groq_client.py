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


class GroqToolCallError(GroqError):
    """A JSON-mode request where the model emitted a native tool call
    instead of JSON (Groq 400 ``tool_use_failed``; gpt-oss does this when
    the prompt describes tools). Carries the call so the caller can still
    act on it."""

    def __init__(self, message: str, name: str, arguments: dict[str, Any]) -> None:
        super().__init__(message)
        self.name = name
        self.arguments = arguments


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

    payload: dict[str, Any] = {
        "model": model,
        "stream": False,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, *messages],
    }
    if model.startswith("openai/gpt-oss"):
        # Reasoning models: keep the hidden reasoning short. Long reasoning
        # makes JSON mode more likely to come back empty, and it's slower.
        payload["reasoning_effort"] = "low"
    try:
        # With a fallback available, a per-minute 429 switches models at
        # once (each model has its own token bucket) instead of sleeping
        # through a minute of backoff while the user watches a spinner.
        body = await _post_json_mode(payload, fail_fast_429=fallback_model is not None)
    except GroqQuotaError:
        if fallback_model is None:
            raise
        logger.warning(
            "groq quota/rate limit on %s; falling back to %s for planning",
            model,
            fallback_model,
        )
        payload["model"] = fallback_model
        payload.pop("reasoning_effort", None)
        body = await _post_json_mode(payload)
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


async def _post_json_mode(
    payload: dict[str, Any], attempts: int = 3, *, fail_fast_429: bool = False
) -> dict[str, Any]:
    """JSON-mode POST that retries Groq's `json_validate_failed` 400s.

    That 400 means the model produced output Groq couldn't validate as
    JSON (often an empty generation from a reasoning model). It's a
    sampling miss, not a contract bug, so a fresh sample usually works.
    """
    for attempt in range(attempts):
        try:
            return await _post_with_retry(
                "/chat/completions", payload, fail_fast_429=fail_fast_429
            )
        except GroqError as exc:
            if "json_validate_failed" not in str(exc) or attempt == attempts - 1:
                raise
            logger.warning("groq json_validate_failed (attempt %d/%d)", attempt + 1, attempts)
    raise AssertionError("unreachable")


async def _post_with_retry(
    path: str,
    payload: dict[str, Any],
    *,
    max_attempts: int = 10,
    fail_fast_429: bool = False,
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
                if resp.status_code == 429 and fail_fast_429:
                    raise GroqQuotaError(
                        f"groq rate limited on {path}, switching model: {resp.text[:200]}"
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
                if "tool_use_failed" in resp.text:
                    raise _tool_call_error(resp)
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


def _tool_call_error(resp: httpx.Response) -> GroqError:
    """Turn a ``tool_use_failed`` 400 into a GroqToolCallError when the
    failed generation parses as a call, else a plain GroqError."""
    text = f"groq {resp.status_code}: {resp.text[:500]}"
    try:
        call = json.loads(resp.json()["error"]["failed_generation"])
        name = call["name"]
        args = call.get("arguments") or {}
        if isinstance(args, str):
            args = json.loads(args)
    except (ValueError, KeyError, TypeError):
        return GroqError(text)
    if not isinstance(name, str) or not isinstance(args, dict):
        return GroqError(text)
    return GroqToolCallError(text, name, args)
