"""Fivo's model gateway: every model call goes through here.

The provider-neutral core is in ``app/gateway/core`` and imports nothing
from the app. This module plugs Fivo in: the catalogue, keys from
settings, health state in Redis, the ``llm_calls`` ledger and the
customer-data policy.

    from app import gateway
    req = gateway.Request(route="json.extract", messages=[...], json_mode=True)
    result = await gateway.complete(req)
    async for kind, value in gateway.stream(gateway.Request(route="chat.agent", ...)):
        ...  # ("text", str) | ("reset", None) | ("tool_calls", list) | ("done", Result)
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal
from typing import Any

from app.config import settings
from app.core import llm_usage
from app.gateway.catalogue import CATALOGUE
from app.gateway.core import (
    Attempt,
    BadRequest,
    GatewayError,
    QuotaExhausted,
    RateLimited,
    Request,
    Result,
    ToolUseRejected,
    Unavailable,
    Usage,
)
from app.gateway.core.adapters import anthropic_sdk, cloudflare_run, openai_compat
from app.gateway.core.catalogue import CUSTOMER_SAFE, Provider, Target
from app.gateway.core.health import FallbackStore, Health, MemoryStore, RedisStore
from app.gateway.core.router import Gateway

__all__ = [
    "Attempt",
    "BadRequest",
    "GatewayError",
    "QuotaExhausted",
    "RateLimited",
    "Request",
    "Result",
    "ToolUseRejected",
    "Unavailable",
    "Usage",
    "complete",
    "get",
    "stream",
]

logger = logging.getLogger(__name__)

_gateway: Gateway | None = None
_pending: set[asyncio.Task[None]] = set()


def _keys(provider: Provider, req: Request) -> dict[str, str] | None:
    if provider.id == "anthropic":
        key = settings.anthropic_api_key
    elif provider.id == "groq":
        key = settings.groq_api_key
    elif provider.id == "gemini":
        key = settings.gemini_api_key
    elif provider.id == "cloudflare":
        if not settings.cloudflare_account_id:
            return None
        key = settings.cloudflare_api_token
        return {"api_key": key, "account_id": settings.cloudflare_account_id} if key else None
    else:
        return None
    return {"api_key": key} if key else None


def _policy(provider: Provider, target: Target, req: Request) -> bool:
    return not (settings.gateway_customer_safe_only and provider.data_use != CUSTOMER_SAFE)


def _sink(req: Request, att: Attempt) -> None:
    ctx = llm_usage.context()
    llm_usage.logger.info(
        "llm_usage %s",
        json.dumps(
            {
                "route": ctx["route"],
                "request_id": ctx["request_id"],
                "gateway_route": req.route,
                "target": att.target,
                "attempt": att.attempt,
                "outcome": att.outcome,
                "ms": att.latency_ms,
                "first_token_ms": att.first_token_ms,
                "n_messages": len(req.messages),
                "chars": llm_usage.composition(req.messages, req.tools),
                "prompt_tokens": att.usage.tokens_in,
                "completion_tokens": att.usage.tokens_out,
                "reasoning_tokens": att.usage.tokens_reasoning,
                "cost": round(att.cost, 6),
                "error": att.error,
            },
            separators=(",", ":"),
        ),
    )
    task = asyncio.get_running_loop().create_task(_write(req, att, ctx.get("request_id")))
    _pending.add(task)
    task.add_done_callback(_pending.discard)


async def _write(req: Request, att: Attempt, request_id: str | None) -> None:
    from app.core.database import async_session_factory
    from app.models.llm_call import LLMCall

    try:
        user_id = uuid.UUID(req.user_id) if req.user_id else None
    except ValueError:
        user_id = None
    try:
        async with async_session_factory() as session:
            session.add(
                LLMCall(
                    user_id=user_id,
                    surface=req.surface,
                    route=req.route,
                    turn_id=req.turn_id,
                    request_id=None if request_id == "-" else request_id,
                    attempt=att.attempt,
                    provider=att.provider,
                    model=att.model,
                    outcome=att.outcome,
                    error=att.error,
                    tokens_in=att.usage.tokens_in,
                    tokens_out=att.usage.tokens_out,
                    tokens_reasoning=att.usage.tokens_reasoning,
                    cost=Decimal(str(round(att.cost, 6))),
                    list_cost=None
                    if att.list_cost is None
                    else Decimal(str(round(att.list_cost, 6))),
                    latency_ms=att.latency_ms,
                    first_token_ms=att.first_token_ms,
                )
            )
            await session.commit()
    except Exception:  # noqa: BLE001 - never fail or slow a model call
        logger.warning("llm_calls write failed", exc_info=True)


async def flush() -> None:
    """Wait for pending ledger writes (tests, shutdown)."""
    if _pending:
        await asyncio.gather(*list(_pending), return_exceptions=True)


def _store() -> Any:
    if settings.gateway_state == "memory":
        return MemoryStore()
    import redis.asyncio as redis

    client = redis.from_url(  # type: ignore[no-untyped-call]
        settings.redis_url, socket_timeout=0.3, socket_connect_timeout=0.3
    )
    return FallbackStore(RedisStore(client))


def get() -> Gateway:
    global _gateway
    if _gateway is None:
        _gateway = Gateway(
            CATALOGUE,
            Health(_store()),
            {
                "openai_compat": openai_compat,
                "anthropic": anthropic_sdk,
                "cloudflare_run": cloudflare_run,
            },
            keys=_keys,
            sink=_sink,
            policy=_policy,
        )
    return _gateway


def set_for_tests(gw: Gateway | None) -> None:
    global _gateway
    _gateway = gw


def _use_stub(req: Request) -> bool:
    """No provider key configured (local dev, tests): answer with the call
    site's stub instead of failing. Never in production."""
    return settings.app_env != "production" and not get().candidates(req)


async def complete(req: Request, *, stub: Result | None = None) -> Result:
    if stub is not None and _use_stub(req):
        return stub
    return await get().complete(req)


async def stream(
    req: Request, *, stub_text: str | None = None
) -> AsyncGenerator[tuple[str, Any], None]:
    if stub_text is not None and _use_stub(req):
        for i in range(0, len(stub_text), 16):
            yield ("text", stub_text[i : i + 16])
        yield ("done", Result(text=stub_text, target="stub"))
        return
    async for event in get().stream(req):
        yield event
