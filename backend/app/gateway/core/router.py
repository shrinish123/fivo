"""The gateway: pick the next healthy target in the route, call it, fall
over on a 429, 5xx, timeout or empty reply, and record every attempt."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from types import ModuleType
from typing import Any

from .adapters import AdapterEnd
from .catalogue import AUDIO, Catalogue, Provider, Target, price
from .errors import (
    BadRequest,
    EmptyReply,
    GatewayError,
    QuotaExhausted,
    RateLimited,
    TargetBroken,
    TooLarge,
    ToolUseRejected,
    Unavailable,
)
from .health import Health, seconds_to_utc_midnight
from .types import Attempt, Request, Result, Usage

logger = logging.getLogger(__name__)

KeyResolver = Callable[[Provider, Request], dict[str, str] | None]
UsageSink = Callable[[Request, Attempt], Awaitable[None] | None]
Policy = Callable[[Provider, Target, Request], bool]

BROKEN_COOL_S = 600
# Skip a target before it fails: fewer tokens left this minute than a
# typical agent call uses.
LOW_TOKENS = 2500


class _Outcome(Exception):
    """Internal: one attempt failed in a way that moves to the next try."""

    def __init__(self, exc: GatewayError, outcome: str, retry_same: bool = False) -> None:
        self.exc, self.outcome, self.retry_same = exc, outcome, retry_same


class Gateway:
    def __init__(
        self,
        catalogue: Catalogue,
        health: Health,
        adapters: dict[str, ModuleType | Any],
        keys: KeyResolver,
        sink: UsageSink | None = None,
        policy: Policy | None = None,
    ) -> None:
        catalogue.validate()
        self.catalogue = catalogue
        self.health = health
        self.adapters = adapters
        self.keys = keys
        self.sink = sink
        self.policy = policy

    # ---- candidates ---------------------------------------------------------

    def candidates(self, req: Request) -> list[tuple[Provider, Target, dict[str, str]]]:
        route = self.catalogue.routes.get(req.route)
        if route is None:
            raise BadRequest(f"unknown route {req.route}")
        if req.pin:
            pinned = self.catalogue.targets.get(req.pin)
            if pinned is None:
                raise BadRequest(f"unknown target {req.pin}")
            order = [pinned]
        else:
            order = self.catalogue.order(req.route, datetime.now(UTC).date())
            if req.prefer:
                order = sorted(order, key=lambda t: t.id != req.prefer)
        out = []
        for t in order:
            p = self.catalogue.providers[t.provider]
            if route.needs not in t.capabilities:
                continue
            if self.policy and not self.policy(p, t, req):
                continue
            creds = self.keys(p, req)
            if creds is None:
                continue
            out.append((p, t, creds))
        return out

    # ---- public calls -------------------------------------------------------

    async def complete(self, req: Request) -> Result:
        result: Result | None = None
        if req.stream:
            async for kind, value in self.stream(req):
                if kind == "done":
                    result = value
            assert result is not None
            return result
        route = self.catalogue.routes.get(req.route)
        audio = route is not None and route.needs == AUDIO
        return await self._run(
            req,
            lambda a, p, t, c, r, tmo: (a.transcribe if audio else a.complete)(p, t, c, r, tmo),
        )

    async def stream(self, req: Request) -> AsyncIterator[tuple[str, Any]]:
        cands = self.candidates(req)  # raises BadRequest on an unknown route
        if not cands:
            raise Unavailable(f"no target configured for {req.route}")
        route = self.catalogue.routes[req.route]
        deadline = time.monotonic() + (req.time_budget_s or route.time_budget_s)
        attempts: list[Attempt] = []
        state = _FailState()
        n = 0
        for provider, target, creds in cands:
            tries_here = 0
            while True:
                if n >= route.max_attempts or deadline - time.monotonic() < 0.5:
                    break
                if await self._blocked(target, state):
                    break
                n += 1
                tries_here += 1
                adapter = self.adapters[target.adapter or provider.adapter]
                since = time.monotonic()
                first: int | None = None
                shown = False
                out_chars = 0
                recorded = False  # the attempt is in the ledger
                try:
                    end: AdapterEnd | None = None
                    try:
                        async for kind, value in adapter.stream(
                            provider,
                            target,
                            creds,
                            req,
                            min(target.timeout_s, deadline - time.monotonic()),
                        ):
                            if kind == "text":
                                if first is None:
                                    first = _ms(since)
                                shown = True
                                out_chars += len(value)
                                yield ("text", value)
                            elif kind == "end":
                                end = value
                    except ToolUseRejected as exc:
                        if exc.call is None:
                            raise _Outcome(exc, "error", retry_same=True) from exc
                        end = AdapterEnd(tool_calls=[exc.call], finish="tool_calls")
                        att = await self._ok(
                            req, provider, target, end, n, since, first, "tool_use_recovered"
                        )
                        recorded = True
                        attempts.append(att)
                        yield ("tool_calls", end.tool_calls)
                        yield ("done", self._result(end, att, attempts))
                        return
                    except GatewayError as exc:
                        raise self._classify(exc) from exc
                    assert end is not None
                    att = await self._ok(req, provider, target, end, n, since, first, "ok")
                    recorded = True
                    attempts.append(att)
                    if end.tool_calls:
                        yield ("tool_calls", end.tool_calls)
                    yield ("done", self._result(end, att, attempts))
                    return
                except (GeneratorExit, asyncio.CancelledError):
                    # The caller stopped reading (a guard replaced the
                    # reply, or the client went away). The provider was
                    # still called: it counts.
                    if not recorded:
                        await asyncio.shield(
                            self._abandoned(req, provider, target, n, since, first, out_chars)
                        )
                    raise
                except _Outcome as o:
                    att = await self._failed(req, provider, target, o, n, since, first, state)
                    attempts.append(att)
                    if isinstance(o.exc, BadRequest):
                        raise o.exc from None
                    if shown:
                        if not req.failover_after_text:
                            raise _public(o.exc) from None
                        yield ("reset", None)
                    if o.retry_same and tries_here < 2:
                        continue
                    break
        raise state.final(req.route)

    # ---- internals ----------------------------------------------------------

    async def _run(self, req: Request, call: Callable[..., Awaitable[AdapterEnd]]) -> Result:
        cands = self.candidates(req)
        if not cands:
            raise Unavailable(f"no target configured for {req.route}")
        route = self.catalogue.routes[req.route]
        deadline = time.monotonic() + (req.time_budget_s or route.time_budget_s)
        attempts: list[Attempt] = []
        state = _FailState()
        n = 0
        for provider, target, creds in cands:
            tries_here = 0
            while True:
                if n >= route.max_attempts or deadline - time.monotonic() < 0.5:
                    break
                if await self._blocked(target, state):
                    break
                n += 1
                tries_here += 1
                since = time.monotonic()
                try:
                    try:
                        end = await call(
                            self.adapters[target.adapter or provider.adapter],
                            provider,
                            target,
                            creds,
                            req,
                            min(target.timeout_s, deadline - time.monotonic()),
                        )
                    except ToolUseRejected as exc:
                        if exc.call is None:
                            raise _Outcome(exc, "error", retry_same=True) from exc
                        end = AdapterEnd(tool_calls=[exc.call], finish="tool_calls")
                    except GatewayError as exc:
                        raise self._classify(exc) from exc
                    att = await self._ok(req, provider, target, end, n, since, None, "ok")
                    attempts.append(att)
                    return self._result(end, att, attempts)
                except asyncio.CancelledError:
                    # The caller stopped waiting (the guards' classifier
                    # ran out of time). The provider was still called.
                    await asyncio.shield(self._abandoned(req, provider, target, n, since, None, 0))
                    raise
                except _Outcome as o:
                    attempts.append(
                        await self._failed(req, provider, target, o, n, since, None, state)
                    )
                    if isinstance(o.exc, BadRequest):
                        raise o.exc from None
                    if o.retry_same and tries_here < 2:
                        continue
                    break
        raise state.final(req.route)

    async def _blocked(self, target: Target, state: _FailState) -> bool:
        blk = await self.health.block(
            target.id, budget_usd=target.daily_budget_usd, daily_requests=target.daily_requests
        )
        if blk is None:
            return False
        logger.info("gateway skips %s: %s", target.id, blk.reason)
        state.note_block(blk.reason, blk.until)
        return True

    @staticmethod
    def _classify(exc: GatewayError) -> _Outcome:
        if isinstance(exc, QuotaExhausted):
            return _Outcome(exc, "quota")
        if isinstance(exc, RateLimited):
            return _Outcome(exc, "rate_limited")
        if isinstance(exc, EmptyReply):
            return _Outcome(exc, "empty", retry_same=True)
        if isinstance(exc, BadRequest):
            return _Outcome(exc, "bad_request")
        if isinstance(exc, TooLarge):
            return _Outcome(exc, "too_large")
        if isinstance(exc, Unavailable) and str(exc).startswith("timeout"):
            return _Outcome(exc, "timeout")
        # A connection that failed before anything was sent: one more try
        # on the same target (it may be the route's only one).
        return _Outcome(exc, "error", retry_same=str(exc).startswith("transport"))

    async def _ok(
        self,
        req: Request,
        provider: Provider,
        target: Target,
        end: AdapterEnd,
        n: int,
        since: float,
        first: int | None,
        outcome: str,
    ) -> Attempt:
        cost, list_cost = price(target, end.usage.tokens_in, end.usage.tokens_out)
        att = Attempt(
            target=target.id,
            provider=provider.id,
            model=target.model,
            attempt=n,
            outcome=outcome,
            latency_ms=_ms(since),
            first_token_ms=first,
            usage=end.usage,
            cost=cost,
            list_cost=list_cost,
        )
        try:
            await self.health.count(target.id, cost)
            await self._headroom(target, end.headers)
        except Exception:  # noqa: BLE001 - health must never fail a call
            logger.warning("gateway health update failed", exc_info=True)
        await self._emit(req, att)
        return att

    async def _abandoned(
        self,
        req: Request,
        provider: Provider,
        target: Target,
        n: int,
        since: float,
        first: int | None,
        out_chars: int,
    ) -> None:
        """Account for a call the caller walked away from. The provider
        never reported usage, so tokens are estimated at four characters
        each: enough for the daily caps and the ledger to see the call."""
        sent = json.dumps([req.messages, req.tools or []], default=str, ensure_ascii=False)
        usage = Usage(tokens_in=len(sent) // 4, tokens_out=out_chars // 4)
        cost, list_cost = price(target, usage.tokens_in, usage.tokens_out)
        att = Attempt(
            target=target.id,
            provider=provider.id,
            model=target.model,
            attempt=n,
            outcome="abandoned",
            latency_ms=_ms(since),
            first_token_ms=first,
            usage=usage,
            cost=cost,
            list_cost=list_cost,
        )
        try:
            await self.health.count(target.id, cost)
        except Exception:  # noqa: BLE001 - health must never fail a call
            logger.warning("gateway health update failed", exc_info=True)
        await self._emit(req, att)

    async def _failed(
        self,
        req: Request,
        provider: Provider,
        target: Target,
        o: _Outcome,
        n: int,
        since: float,
        first: int | None,
        state: _FailState,
    ) -> Attempt:
        att = Attempt(
            target=target.id,
            provider=provider.id,
            model=target.model,
            attempt=n,
            outcome=o.outcome,
            latency_ms=_ms(since),
            first_token_ms=first,
            error=f"{type(o.exc).__name__}: {o.exc}"[:200],
        )
        logger.warning("gateway %s attempt %d on %s: %s", req.route, n, target.id, att.error)
        try:
            exc = o.exc
            if isinstance(exc, RateLimited):
                until = exc.retry_at.timestamp() if exc.retry_at else time.time() + 20
                if isinstance(exc, QuotaExhausted) and not exc.retry_at:
                    until = time.time() + seconds_to_utc_midnight()
                await self.health.cool(target.id, until - time.time(), o.outcome)
                state.note_limit(isinstance(exc, QuotaExhausted), until)
            elif isinstance(exc, TargetBroken):
                await self.health.cool(target.id, BROKEN_COOL_S, "broken")
                state.note_error()
            elif isinstance(exc, TooLarge):
                pass  # healthy, just not for this request
            elif not isinstance(exc, BadRequest):
                await self.health.failure(target.id)
                state.note_error()
        except Exception:  # noqa: BLE001
            logger.warning("gateway health update failed", exc_info=True)
        await self._emit(req, att)
        return att

    async def _headroom(self, target: Target, headers: dict[str, str]) -> None:
        from .adapters.openai_compat import _duration

        req_left, tok_left = (
            headers.get("x-ratelimit-remaining-requests"),
            headers.get("x-ratelimit-remaining-tokens"),
        )
        if req_left is not None and req_left.isdigit() and int(req_left) == 0:
            secs = _duration(headers.get("x-ratelimit-reset-requests", "")) or 20
            await self.health.cool(target.id, secs, "rate_limited")
        elif tok_left is not None and tok_left.isdigit() and int(tok_left) < LOW_TOKENS:
            secs = _duration(headers.get("x-ratelimit-reset-tokens", "")) or 10
            await self.health.cool(target.id, secs, "rate_limited")

    async def _emit(self, req: Request, att: Attempt) -> None:
        if self.sink is None:
            return
        try:
            r = self.sink(req, att)
            if r is not None:
                await r
        except Exception:  # noqa: BLE001 - the ledger must never fail a call
            logger.warning("gateway usage sink failed", exc_info=True)

    @staticmethod
    def _result(end: AdapterEnd, att: Attempt, attempts: list[Attempt]) -> Result:
        return Result(
            text=end.text,
            tool_calls=end.tool_calls,
            usage=end.usage,
            target=att.target,
            attempts=list(attempts),
            cost=sum(a.cost for a in attempts),
            finish=end.finish,
            extra=end.extra,
        )


class _FailState:
    def __init__(self) -> None:
        self.limited = 0
        self.quota = 0
        self.errors = 0
        self.earliest: float | None = None

    def _until(self, until: float | None) -> None:
        if until is not None and (self.earliest is None or until < self.earliest):
            self.earliest = until

    def note_limit(self, quota: bool, until: float | None) -> None:
        self.quota += quota
        self.limited += not quota
        self._until(until)

    def note_block(self, reason: str, until: float | None) -> None:
        if reason in ("quota", "daily_budget", "daily_requests"):
            self.note_limit(True, until)
        elif reason == "rate_limited":
            self.note_limit(False, until)
        else:
            self.errors += 1

    def note_error(self) -> None:
        self.errors += 1

    def final(self, route: str) -> GatewayError:
        retry_at = datetime.fromtimestamp(self.earliest, UTC) if self.earliest else None
        if self.errors == 0 and self.quota and not self.limited:
            return QuotaExhausted(f"{route}: daily limits reached", retry_at)
        if self.errors == 0 and (self.limited or self.quota):
            return RateLimited(f"{route}: every target is busy", retry_at)
        return Unavailable(f"{route}: no target answered")


def _public(exc: GatewayError) -> GatewayError:
    if isinstance(exc, (RateLimited, BadRequest, ToolUseRejected)):
        return exc
    if isinstance(exc, Unavailable):
        return exc
    return Unavailable(str(exc))


def _ms(since: float) -> int:
    return round((time.monotonic() - since) * 1000)
