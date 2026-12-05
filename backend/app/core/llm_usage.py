"""Request context and the ``llm_usage`` log line for model calls.

:class:`LLMUsageContextMiddleware` tags every request with its route and a
short request id; the model gateway puts both on its ``llm_usage`` line
(one per attempt) and in the ``llm_calls`` ledger. The line also carries
the chars sent per kind of message (:func:`composition`), to trace what
made a prompt large; tokens and cost per user are in the ledger.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from contextvars import ContextVar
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


class LLMUsageContextMiddleware:
    """Tags every model call made while serving a request with its route."""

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


def composition(
    messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None
) -> dict[str, int]:
    """Chars sent, by kind of message."""
    parts: dict[str, int] = {}
    for m in messages:
        content = m.get("content")
        role = m.get("role")
        if not isinstance(content, str):
            kind, size = "image_or_parts", len(json.dumps(content))
        elif role == "system":
            kind, size = "system", len(content)
        elif role == "tool":
            kind, size = "tool_results", len(content)
        else:
            kind, size = f"{role}_text", len(content)
        parts[kind] = parts.get(kind, 0) + size
    if tools:
        parts["tool_definitions"] = len(json.dumps(tools, separators=(",", ":")))
    return parts
