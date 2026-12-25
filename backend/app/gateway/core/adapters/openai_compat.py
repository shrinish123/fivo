"""OpenAI-compatible chat completions: Groq, Gemini's OpenAI endpoint,
Cloudflare Workers AI, and later OpenAI itself."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from ..catalogue import Provider, Target
from ..errors import (
    BadRequest,
    EmptyReply,
    QuotaExhausted,
    RateLimited,
    TargetBroken,
    TooLarge,
    ToolUseRejected,
    Unavailable,
)
from ..types import Request, Usage
from . import AdapterEnd

logger = logging.getLogger(__name__)

_DAILY = ("per day", "(tpd)", "(rpd)", "perday", "daily")
# Google's documented placeholder for a tool call Gemini didn't make (a
# turn that started on another provider): it skips signature validation.
# https://ai.google.dev/gemini-api/docs/thought-signatures (FAQ)
FOREIGN_SIGNATURE = "skip_thought_signature_validator"


def _base(provider: Provider, creds: dict[str, str]) -> str:
    return provider.base_url.format(**creds)


def _messages(provider: Provider, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Thought signatures ride on tool calls as ``extra_content``. Gemini
    needs one on the first tool call of every assistant message (the
    placeholder when another model made the call); other providers get the
    field stripped."""
    out = []
    for m in messages:
        calls = m.get("tool_calls")
        if not calls:
            out.append(m)
            continue
        if provider.thought_signatures:
            first = calls[0]
            if not (first.get("extra_content") or {}).get("google", {}).get("thought_signature"):
                first = {
                    **first,
                    "extra_content": {"google": {"thought_signature": FOREIGN_SIGNATURE}},
                }
            calls = [first, *calls[1:]]
        else:
            calls = [{k: v for k, v in c.items() if k != "extra_content"} for c in calls]
        out.append({**m, "tool_calls": calls})
    return out


def _payload(provider: Provider, target: Target, req: Request, stream: bool) -> dict[str, Any]:
    p: dict[str, Any] = {
        "model": target.model,
        "messages": _messages(provider, req.messages),
        "stream": stream,
    }
    if req.temperature is not None and not target.no_temperature:
        p["temperature"] = req.temperature
    if req.tools:
        p["tools"] = req.tools
        p["tool_choice"] = req.tool_choice
    if req.max_output_tokens:
        p["max_tokens"] = req.max_output_tokens
    if req.json_mode:
        p["response_format"] = {"type": "json_object"}
    p.update(provider.extra)
    p.update(target.extra)
    if not stream:
        p.pop("stream_options", None)
    return p


def _retry_seconds(resp: httpx.Response, body: str) -> float:
    for h in ("retry-after", "x-ratelimit-reset-requests", "x-ratelimit-reset-tokens"):
        v = resp.headers.get(h)
        if v:
            secs = _duration(v)
            if secs is not None:
                return secs
    m = re.search(r"try again in ((?:\d+h)?(?:\d+m)?[\d.]+s)", body) or re.search(
        r'"retryDelay":\s*"([\d.]+)s"', body
    )
    if m:
        secs = _duration(m.group(1) if m.group(1).endswith("s") else m.group(1) + "s")
        if secs is not None:
            return secs
    return 20.0


def _duration(v: str) -> float | None:
    """'12', '1.5s', '2m30.5s', '1h2m3s' -> seconds."""
    v = v.strip()
    try:
        return float(v)
    except ValueError:
        pass
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)s)?(?:([\d.]+)ms)?", v)
    if not m or not any(m.groups()):
        return None
    h, mi, s, ms = m.groups()
    return int(h or 0) * 3600 + int(mi or 0) * 60 + float(s or 0) + float(ms or 0) / 1000


def _error(resp: httpx.Response, body: str) -> Exception:
    status = resp.status_code
    low = body.lower()
    retry_at = datetime.now(UTC) + timedelta(seconds=_retry_seconds(resp, body))
    if status == 429:
        if any(s in low for s in _DAILY):
            return QuotaExhausted("daily quota used up", retry_at)
        return RateLimited("rate limited", retry_at)
    if status == 400 and "tool_use_failed" in low:
        return ToolUseRejected("tool call refused", _rejected_call(body))
    if status == 400:
        return BadRequest(f"upstream 400: {_message(body)}")
    if status == 413:
        # Too large for this tier: a long chat, not a broken target.
        return TooLarge("upstream 413")
    if status in (401, 403, 404):
        # Bad key or model gone.
        return TargetBroken(f"upstream {status}")
    if status in (408, 409) or status >= 500:
        return Unavailable(f"upstream {status}")
    return BadRequest(f"upstream {status}")


def _message(body: str) -> str:
    """The provider's own error message, short, for logs and the ledger."""
    try:
        data = json.loads(body)
        data = data[0] if isinstance(data, list) else data
        msg = str(data["error"]["message"])
    except (ValueError, KeyError, TypeError, IndexError):
        msg = body
    return re.sub(r"\s+", " ", msg)[:140]


def _rejected_call(body: str) -> dict[str, str] | None:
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


def _usage(obj: dict[str, Any] | None) -> Usage | None:
    if not obj:
        return None
    details = obj.get("completion_tokens_details") or {}
    return Usage(
        tokens_in=obj.get("prompt_tokens"),
        tokens_out=obj.get("completion_tokens"),
        tokens_reasoning=details.get("reasoning_tokens"),
    )


def _merge_tool_call(calls: dict[int, dict[str, Any]], tc: dict[str, Any]) -> None:
    slot = calls.setdefault(tc.get("index", len(calls)), {"id": "", "name": "", "arguments": ""})
    if tc.get("id"):
        slot["id"] = tc["id"]
    if tc.get("extra_content"):
        slot["extra_content"] = tc["extra_content"]  # Gemini's thought signature
    fn = tc.get("function") or {}
    if fn.get("name"):
        slot["name"] += fn["name"]
    args = fn.get("arguments")
    if isinstance(args, dict):  # some hosts send the object, not a string
        slot["arguments"] += json.dumps(args)
    elif args:
        slot["arguments"] += args


def _headers(creds: dict[str, str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {creds['api_key']}", "Content-Type": "application/json"}


def _keep(headers: httpx.Headers) -> dict[str, str]:
    return {k: v for k, v in headers.items() if k.startswith("x-ratelimit") or k == "retry-after"}


async def stream(
    provider: Provider, target: Target, creds: dict[str, str], req: Request, timeout: float
) -> AsyncIterator[tuple[str, Any]]:
    payload = _payload(provider, target, req, stream=True)
    calls: dict[int, dict[str, Any]] = {}
    usage: Usage | None = None
    finish = "stop"
    text: list[str] = []
    t = httpx.Timeout(connect=min(10.0, timeout), read=timeout, write=10.0, pool=10.0)
    try:
        async with (
            httpx.AsyncClient(timeout=t) as client,
            client.stream(
                "POST",
                f"{_base(provider, creds)}/chat/completions",
                json=payload,
                headers=_headers(creds),
            ) as resp,
        ):
            if resp.status_code >= 400:
                body = (await resp.aread()).decode(errors="replace")
                logger.warning(
                    "%s %d: %s",
                    target.id,
                    resp.status_code,
                    re.sub(r"org_\w+", "org_***", body)[:300],
                )
                raise _error(resp, body)
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if obj.get("error"):
                    err = json.dumps(obj)
                    logger.warning("%s stream error: %s", target.id, err[:300])
                    if "tool_use_failed" in err:
                        raise ToolUseRejected("tool call refused", _rejected_call(err))
                    raise Unavailable("stream error")
                usage = _usage(obj.get("usage") or (obj.get("x_groq") or {}).get("usage")) or usage
                for choice in obj.get("choices") or []:
                    delta = choice.get("delta") or {}
                    if delta.get("content"):
                        text.append(delta["content"])
                        yield ("text", delta["content"])
                    for tc in delta.get("tool_calls") or []:
                        _merge_tool_call(calls, tc)
                    if choice.get("finish_reason"):
                        finish = choice["finish_reason"]
            headers = _keep(resp.headers)
    except httpx.TimeoutException as exc:
        raise Unavailable(f"timeout: {type(exc).__name__}") from exc
    except httpx.HTTPError as exc:
        raise Unavailable(f"transport: {type(exc).__name__}") from exc
    tool_calls = [calls[i] for i in sorted(calls)]
    if not tool_calls and not "".join(text).strip():
        raise EmptyReply("empty reply")
    yield (
        "end",
        AdapterEnd(
            text="".join(text),
            tool_calls=tool_calls,
            usage=usage or Usage(),
            finish="tool_calls" if tool_calls else ("length" if finish == "length" else "stop"),
            headers=headers,
        ),
    )


async def complete(
    provider: Provider, target: Target, creds: dict[str, str], req: Request, timeout: float
) -> AdapterEnd:
    payload = _payload(provider, target, req, stream=False)
    t = httpx.Timeout(connect=min(10.0, timeout), read=timeout, write=30.0, pool=10.0)
    try:
        async with httpx.AsyncClient(timeout=t) as client:
            resp = await client.post(
                f"{_base(provider, creds)}/chat/completions", json=payload, headers=_headers(creds)
            )
    except httpx.TimeoutException as exc:
        raise Unavailable(f"timeout: {type(exc).__name__}") from exc
    except httpx.HTTPError as exc:
        raise Unavailable(f"transport: {type(exc).__name__}") from exc
    if resp.status_code >= 400:
        logger.warning(
            "%s %d: %s",
            target.id,
            resp.status_code,
            re.sub(r"org_\w+", "org_***", resp.text)[:300],
        )
        raise _error(resp, resp.text)
    try:
        body = resp.json()
        choice = body["choices"][0]
        msg = choice.get("message") or {}
    except (ValueError, KeyError, IndexError) as exc:
        raise Unavailable("unreadable response") from exc
    calls: dict[int, dict[str, Any]] = {}
    for i, tc in enumerate(msg.get("tool_calls") or []):
        _merge_tool_call(calls, {**tc, "index": i})
    text = msg.get("content") or ""
    if not calls and not text.strip():
        raise EmptyReply("empty reply")
    return AdapterEnd(
        text=text,
        tool_calls=[calls[i] for i in sorted(calls)],
        usage=_usage(body.get("usage")) or Usage(),
        finish="tool_calls"
        if calls
        else ("length" if choice.get("finish_reason") == "length" else "stop"),
        headers=_keep(resp.headers),
    )


async def transcribe(
    provider: Provider, target: Target, creds: dict[str, str], req: Request, timeout: float
) -> AdapterEnd:
    assert req.audio is not None
    filename, data, content_type = req.audio
    form = {"model": target.model, "response_format": "json"}
    if req.language:
        form["language"] = req.language
    t = httpx.Timeout(connect=min(10.0, timeout), read=timeout, write=30.0, pool=10.0)
    try:
        async with httpx.AsyncClient(timeout=t) as client:
            resp = await client.post(
                f"{_base(provider, creds)}/audio/transcriptions",
                headers={"Authorization": f"Bearer {creds['api_key']}"},
                data=form,
                files={"file": (filename, data, content_type)},
            )
    except httpx.TimeoutException as exc:
        raise Unavailable(f"timeout: {type(exc).__name__}") from exc
    except httpx.HTTPError as exc:
        raise Unavailable(f"transport: {type(exc).__name__}") from exc
    if resp.status_code >= 400:
        logger.warning("%s %d: %s", target.id, resp.status_code, resp.text[:300])
        raise _error(resp, resp.text)
    body = resp.json()
    return AdapterEnd(
        text=body.get("text", ""),
        headers=_keep(resp.headers),
        extra={"language": body.get("language"), "duration": body.get("duration")},
    )
