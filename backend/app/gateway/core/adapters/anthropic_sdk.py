"""Claude through Anthropic's SDK. Translates the OpenAI-shaped messages
and tools Fivo uses into Anthropic's, and the reply back."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import anthropic

from ..catalogue import Provider, Target
from ..errors import BadRequest, EmptyReply, QuotaExhausted, RateLimited, TargetBroken, Unavailable
from ..types import Request, Usage
from . import AdapterEnd

logger = logging.getLogger(__name__)

DEFAULT_MAX_TOKENS = 2048
_ID_OK = re.compile(r"[^a-zA-Z0-9_-]")
_clients: dict[str, anthropic.AsyncAnthropic] = {}


def _client(key: str) -> anthropic.AsyncAnthropic:
    if key not in _clients:
        # No SDK retries: the gateway moves to the next target instead.
        _clients[key] = anthropic.AsyncAnthropic(api_key=key, max_retries=0)
    return _clients[key]


def _tool_id(raw: str) -> str:
    return _ID_OK.sub("_", raw) or "call"


def _parts(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []
    blocks: list[dict[str, Any]] = []
    for part in content or []:
        if part.get("type") == "text" and part.get("text"):
            blocks.append({"type": "text", "text": part["text"]})
        elif part.get("type") == "image_url":
            url = (part.get("image_url") or {}).get("url", "")
            m = re.match(r"data:([^;]+);base64,(.*)", url, re.S)
            if m:
                blocks.append(
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": m.group(1), "data": m.group(2)},
                    }
                )
            else:
                blocks.append({"type": "image", "source": {"type": "url", "url": url}})
    return blocks


def convert_messages(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """OpenAI chat messages -> (system, Anthropic messages). Tool results
    become user ``tool_result`` blocks; same-role neighbours are merged."""
    system: list[str] = []
    out: list[dict[str, Any]] = []

    def add(role: str, blocks: list[dict[str, Any]]) -> None:
        if not blocks:
            return
        if out and out[-1]["role"] == role:
            out[-1]["content"].extend(blocks)
        else:
            out.append({"role": role, "content": blocks})

    for m in messages:
        role = m.get("role")
        if role == "system":
            if isinstance(m.get("content"), str):
                system.append(m["content"])
        elif role == "user":
            add("user", _parts(m.get("content")))
        elif role == "assistant":
            blocks = _parts(m.get("content"))
            for tc in m.get("tool_calls") or []:
                fn = tc.get("function") or {}
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": _tool_id(tc.get("id", "")),
                        "name": fn.get("name", ""),
                        "input": args if isinstance(args, dict) else {},
                    }
                )
            add("assistant", blocks)
        elif role == "tool":
            content = m.get("content")
            add(
                "user",
                [
                    {
                        "type": "tool_result",
                        "tool_use_id": _tool_id(m.get("tool_call_id", "")),
                        "content": content if isinstance(content, str) else json.dumps(content),
                    }
                ],
            )
    # Tool results must come first in their user message.
    for msg in out:
        if msg["role"] == "user":
            msg["content"].sort(key=lambda b: 0 if b["type"] == "tool_result" else 1)
    return "\n\n".join(system), out


def convert_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    if not tools:
        return None
    out = []
    for t in tools:
        fn = t.get("function") or t
        out.append(
            {
                "name": fn["name"],
                "description": fn.get("description", ""),
                "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
            }
        )
    return out


def _kwargs(target: Target, req: Request) -> dict[str, Any]:
    system, messages = convert_messages(req.messages)
    if req.json_mode:
        system = (
            system + "\n\n" if system else ""
        ) + "Reply with one JSON object only, no other text."
    kw: dict[str, Any] = {
        "model": target.model,
        "max_tokens": req.max_output_tokens or DEFAULT_MAX_TOKENS,
        "messages": messages,
    }
    if system:
        kw["system"] = system
    tools = convert_tools(req.tools)
    if tools:
        kw["tools"] = tools
        kw["tool_choice"] = {
            "type": {"auto": "auto", "none": "none", "required": "any"}.get(
                req.tool_choice, "auto"
            )
        }
    if req.temperature is not None and not target.no_temperature:
        kw["temperature"] = req.temperature
    kw.update(target.extra)
    return kw


def _error(exc: Exception) -> Exception:
    if isinstance(exc, anthropic.RateLimitError):
        try:
            secs = float(exc.response.headers.get("retry-after", "20"))
        except ValueError:
            secs = 20.0
        retry_at = datetime.now(UTC) + timedelta(seconds=secs)
        if "daily" in str(exc).lower() or "credit" in str(exc).lower():
            return QuotaExhausted("daily quota used up", retry_at)
        return RateLimited("rate limited", retry_at)
    if isinstance(
        exc,
        (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError),
    ):
        return TargetBroken(f"upstream {exc.status_code}")
    if isinstance(exc, anthropic.BadRequestError):
        if "credit balance" in str(exc).lower():
            return QuotaExhausted("credit used up", datetime.now(UTC) + timedelta(hours=6))
        return BadRequest("upstream 400")
    if isinstance(exc, anthropic.APITimeoutError):
        return Unavailable("timeout")
    if isinstance(exc, anthropic.APIConnectionError):
        return Unavailable("transport")
    if isinstance(exc, anthropic.APIStatusError):
        return Unavailable(f"upstream {exc.status_code}")
    return Unavailable(type(exc).__name__)


def _end(message: Any) -> AdapterEnd:
    text = "".join(b.text for b in message.content if b.type == "text")
    calls = [
        {"id": b.id, "name": b.name, "arguments": json.dumps(b.input)}
        for b in message.content
        if b.type == "tool_use"
    ]
    if message.stop_reason == "refusal" or (not calls and not text.strip()):
        raise EmptyReply(f"no reply ({message.stop_reason})")
    u = message.usage
    return AdapterEnd(
        text=text,
        tool_calls=calls,
        usage=Usage(
            tokens_in=(u.input_tokens or 0)
            + (getattr(u, "cache_read_input_tokens", 0) or 0)
            + (getattr(u, "cache_creation_input_tokens", 0) or 0),
            tokens_out=u.output_tokens,
        ),
        finish="tool_calls"
        if calls
        else ("length" if message.stop_reason == "max_tokens" else "stop"),
    )


async def stream(
    provider: Provider, target: Target, creds: dict[str, str], req: Request, timeout: float
) -> AsyncIterator[tuple[str, Any]]:
    client = _client(creds["api_key"]).with_options(timeout=timeout)
    try:
        async with client.messages.stream(**_kwargs(target, req)) as s:
            async for piece in s.text_stream:
                if piece:
                    yield ("text", piece)
            message = await s.get_final_message()
    except anthropic.APIError as exc:
        logger.warning("%s: %s", target.id, type(exc).__name__)
        raise _error(exc) from exc
    yield ("end", _end(message))


async def complete(
    provider: Provider, target: Target, creds: dict[str, str], req: Request, timeout: float
) -> AdapterEnd:
    client = _client(creds["api_key"]).with_options(timeout=timeout)
    try:
        message = await client.messages.create(**_kwargs(target, req))
    except anthropic.APIError as exc:
        logger.warning("%s: %s", target.id, type(exc).__name__)
        raise _error(exc) from exc
    end = _end(message)
    if req.json_mode:
        end.text = re.sub(r"^```(?:json)?\s*|\s*```$", "", end.text.strip())
    return end
