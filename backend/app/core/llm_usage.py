"""Per-call LLM usage records, to see where Groq tokens go.

Every Groq HTTP attempt (including retries and failures) emits one
``llm_usage`` log line with:

- where it came from: the HTTP route and a short request id (set by
  :class:`LLMUsageContextMiddleware`), plus the first calling function
  outside the Groq client modules;
- what was sent: chars per kind of message (system prompt, user text,
  assistant text, planner envelopes, tool results), so a large prompt can
  be traced to the part that made it large;
- what Groq counted: prompt, completion and reasoning tokens, and the
  remaining-tokens rate-limit header.

Set ``LLM_USAGE_FILE`` to also append each record as a JSON line to that
file (used by ``scripts/llm_usage_report.py``).
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import time
import uuid
from contextvars import ContextVar
from types import FrameType
from typing import Any

logger = logging.getLogger("fivo.llm_usage")
# The app doesn't configure logging, so INFO from an ordinary logger is
# dropped (the root logger stops at WARNING). These lines are the whole
# point of this module, so the logger writes them itself.
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False

_ctx: ContextVar[dict[str, str] | None] = ContextVar("llm_usage_ctx", default=None)

_ID_SEGMENT = re.compile(r"/[0-9a-fA-F-]{16,}(?=/|$)")
_CLIENT_MODULES = (
    "app.core.llm_usage",
    "app.agent.groq_client",
    "app.services.ai_service",
    "app.gateway",
)


class LLMUsageContextMiddleware:
    """Tags every LLM call made while serving a request with its route."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        route = f"{scope['method']} {_ID_SEGMENT.sub('/{id}', scope['path'])}"
        token = _ctx.set({"route": route, "request_id": uuid.uuid4().hex[:8]})
        try:
            await self.app(scope, receive, send)
        finally:
            _ctx.reset(token)


def context() -> dict[str, str]:
    """Route and request id of the request being served, if any."""
    return _ctx.get() or {"route": "background", "request_id": "-"}


def started() -> float:
    return time.monotonic()


def _caller() -> str:
    frame: FrameType | None = sys._getframe(1)
    while frame is not None:
        module = frame.f_globals.get("__name__", "")
        if not module.startswith((*_CLIENT_MODULES, "asyncio", "contextlib")):
            return f"{module.removeprefix('app.')}.{frame.f_code.co_name}"
        frame = frame.f_back
    return "unknown"


def _composition(payload: dict[str, Any]) -> dict[str, int]:
    """Chars sent, by kind of message."""
    parts: dict[str, int] = {}
    for m in payload.get("messages", []):
        content = m.get("content")
        role = m.get("role")
        if not isinstance(content, str):
            kind, size = "image_or_parts", len(json.dumps(content))
        elif role == "system":
            kind, size = "system", len(content)
        elif role == "user" and content.startswith('{"tool_results"'):
            kind, size = "tool_results", len(content)
        elif role == "assistant" and content.lstrip().startswith("{"):
            kind, size = "planner_envelope", len(content)
        else:
            kind, size = f"{role}_text", len(content)
        parts[kind] = parts.get(kind, 0) + size
    if payload.get("tools"):
        parts["tool_definitions"] = len(json.dumps(payload["tools"], separators=(",", ":")))
    return parts


def record(
    *,
    payload: dict[str, Any],
    since: float,
    status: int,
    usage: dict[str, Any] | None = None,
    headers: Any = None,
    attempt: int = 0,
    error: str | None = None,
) -> None:
    ctx = _ctx.get() or {"route": "background", "request_id": "-"}
    usage = usage or {}
    details = usage.get("completion_tokens_details") or {}
    rec: dict[str, Any] = {
        "ts": round(time.time(), 3),
        "route": ctx["route"],
        "request_id": ctx["request_id"],
        "caller": _caller(),
        "model": payload.get("model"),
        "stream": bool(payload.get("stream")),
        "status": status,
        "attempt": attempt,
        "ms": round((time.monotonic() - since) * 1000),
        "n_messages": len(payload.get("messages", [])),
        "chars": _composition(payload),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "reasoning_tokens": details.get("reasoning_tokens"),
        "total_tokens": usage.get("total_tokens"),
    }
    if headers is not None:
        rec["remaining_tokens"] = headers.get("x-ratelimit-remaining-tokens")
        rec["remaining_requests"] = headers.get("x-ratelimit-remaining-requests")
    if error:
        rec["error"] = re.sub(r"org_\w+", "org_***", error)[:240]
    line = json.dumps(rec, separators=(",", ":"))
    logger.info("llm_usage %s", line)
    path = os.environ.get("LLM_USAGE_FILE")
    if path:
        with open(path, "a") as f:
            f.write(line + "\n")


def stream_usage(obj: dict[str, Any]) -> dict[str, Any] | None:
    """Usage from a streamed chunk: Groq puts it under ``x_groq`` on the last one."""
    return obj.get("usage") or (obj.get("x_groq") or {}).get("usage")
