"""Async Groq client for the agent's tool-calling loop.

One function, :func:`stream_round`: a single streamed chat completion with
native ``tools``. It yields reply text as it arrives and, at the end, any
tool calls the model made. The agent loop runs rounds until the model
answers without calling a tool, so one model both plans and replies.

No in-process retry stack: a per-minute 429 raises
:class:`GroqRateLimitError` straight away so the caller can switch to a
model with its own token bucket, or tell the user, instead of sleeping
through a minute of backoff while they watch a spinner.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from app.config import settings
from app.core import llm_usage
from app.gateway.core.errors import GatewayError, QuotaExhausted, RateLimited, ToolUseRejected

logger = logging.getLogger(__name__)


# These subclass the gateway's errors, so callers can catch one set of
# errors whichever path (this client or the gateway) made the call.
class GroqError(GatewayError):
    """Any non-recoverable Groq failure."""


class GroqRateLimitError(GroqError, RateLimited):
    """Per-minute 429. Each Groq model has its own bucket, so another
    model may still have room."""


class GroqQuotaError(GroqRateLimitError, QuotaExhausted):
    """429 for the *daily* (TPD) quota: this model is done until the daily
    window rolls over."""


class GroqToolUseError(GroqError, ToolUseRejected):
    """Groq 400 ``tool_use_failed``: Groq rejected the model's tool call
    (schema mismatch, or a tool not offered). ``call`` holds the rejected
    call when Groq returned it, so the caller can still run it: the tool's
    own args model is the real validator. Otherwise a fresh sample usually
    works."""

    def __init__(self, message: str, call: dict[str, str] | None = None) -> None:
        Exception.__init__(self, message)
        self.call = call


def _headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }


async def stream_round(
    messages: Sequence[dict[str, Any]],
    *,
    tools: list[dict[str, Any]] | None,
    model: str,
    tool_choice: str = "auto",
    temperature: float = 0.2,
) -> AsyncIterator[tuple[str, Any]]:
    """One model call. Yields ``("text", delta)`` while the reply streams,
    then ``("tool_calls", [{id, name, arguments}])`` if the model called
    tools (``arguments`` is the raw JSON string).

    Without ``groq_api_key`` (local dev, tests) it yields a deterministic
    stub reply and no tool calls.
    """
    if not settings.groq_api_key:
        last_user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        for chunk in _chunk(f"[dev-stub] {last_user}", size=16):
            yield ("text", chunk)
        return

    payload: dict[str, Any] = {
        "model": model,
        "stream": True,
        "temperature": temperature,
        "messages": list(messages),
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = tool_choice
    if model.startswith("openai/gpt-oss"):
        # Reasoning models: keep the hidden reasoning short; it counts
        # against the token budget and delays the first word.
        payload["reasoning_effort"] = "low"

    calls: dict[int, dict[str, str]] = {}
    timeout = httpx.Timeout(connect=10.0, read=120.0, write=10.0, pool=10.0)
    for attempt in range(2):
        since = llm_usage.started()
        usage: dict[str, Any] | None = None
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
                    body = (await resp.aread()).decode(errors="replace")
                    llm_usage.record(
                        payload=payload,
                        since=since,
                        status=resp.status_code,
                        headers=resp.headers,
                        attempt=attempt,
                        error=body,
                    )
                    # The body carries org ids and billing URLs: log it,
                    # never put it in an exception that could reach SSE.
                    logger.warning("groq round %d body: %s", resp.status_code, body[:500])
                    raise _error_for(resp.status_code, body)
                try:
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[len("data:") :].strip()
                        if data == "[DONE]":
                            break
                        try:
                            obj = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        if obj.get("error"):
                            logger.warning("groq round stream error: %s", str(obj)[:500])
                            raise _error_for(400, json.dumps(obj))
                        usage = llm_usage.stream_usage(obj) or usage
                        for choice in obj.get("choices", []):
                            delta = choice.get("delta") or {}
                            if delta.get("content"):
                                yield ("text", delta["content"])
                            for tc in delta.get("tool_calls") or []:
                                _merge_tool_call(calls, tc)
                finally:
                    llm_usage.record(
                        payload=payload,
                        since=since,
                        status=resp.status_code,
                        usage=usage,
                        headers=resp.headers,
                        attempt=attempt,
                    )
            break
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            # Nothing was sent or yielded yet, so one retry is safe.
            if attempt == 1:
                raise GroqError(f"groq unreachable: {type(exc).__name__}") from exc
            await asyncio.sleep(0.5)
        except httpx.HTTPError as exc:
            raise GroqError(f"groq stream failed: {type(exc).__name__}") from exc

    if calls:
        yield ("tool_calls", [calls[i] for i in sorted(calls)])


def _merge_tool_call(calls: dict[int, dict[str, str]], tc: dict[str, Any]) -> None:
    """Tool calls stream in pieces keyed by index: the id and name arrive
    once, the arguments JSON may arrive in fragments."""
    slot = calls.setdefault(tc.get("index", len(calls)), {"id": "", "name": "", "arguments": ""})
    if tc.get("id"):
        slot["id"] = tc["id"]
    fn = tc.get("function") or {}
    if fn.get("name"):
        slot["name"] += fn["name"]
    if fn.get("arguments"):
        slot["arguments"] += fn["arguments"]


def _error_for(status: int, body: str) -> GroqError:
    if status == 429:
        if "tokens per day" in body or "(TPD)" in body:
            return GroqQuotaError("groq daily token quota exhausted")
        return GroqRateLimitError("groq rate-limited (per-minute)")
    if "tool_use_failed" in body:
        return GroqToolUseError("groq tool_use_failed", _rejected_call(body))
    return GroqError(f"groq upstream {status}")


def _rejected_call(body: str) -> dict[str, str] | None:
    """The call Groq refused, from ``error.failed_generation``."""
    try:
        call = json.loads(json.loads(body)["error"]["failed_generation"])
        name, args = call["name"], call.get("arguments") or {}
        if isinstance(args, str):
            args = json.loads(args)
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(name, str) or not isinstance(args, dict):
        return None
    return {"id": "", "name": name, "arguments": json.dumps(args)}


def _chunk(s: str, *, size: int) -> list[str]:
    return [s[i : i + size] for i in range(0, len(s), size)] or [""]
