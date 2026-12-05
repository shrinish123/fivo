"""Health and limits: cooldowns, failure counts, daily counters and the
off switch, per target. Nothing here is per user.

Two stores: Redis, so every server process agrees, and process memory.
:class:`FallbackStore` uses Redis and drops to memory for 30 s whenever
Redis errors, so a Redis outage never stops a model call.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

logger = logging.getLogger(__name__)

FAILURE_WINDOW_S = 60
FAILURES_TO_PAUSE = 3
PAUSE_S = 60
SWITCH_ON, SWITCH_PAUSED, SWITCH_OFF = "on", "paused", "off"


@dataclass
class Block:
    reason: str  # rate_limited, quota, failing, paused, off, daily_budget, daily_requests
    until: float | None  # epoch seconds; None = until switched back on


class StateStore(Protocol):
    async def get(self, key: str) -> str | None: ...
    async def set(self, key: str, value: str, ttl_s: float | None) -> None: ...
    async def incr(self, key: str, amount: float, ttl_s: float) -> float: ...
    async def delete(self, key: str) -> None: ...


class MemoryStore:
    def __init__(self) -> None:
        self._d: dict[str, tuple[str, float | None]] = {}

    def _live(self, key: str) -> str | None:
        item = self._d.get(key)
        if item is None:
            return None
        value, exp = item
        if exp is not None and exp <= time.time():
            self._d.pop(key, None)
            return None
        return value

    async def get(self, key: str) -> str | None:
        return self._live(key)

    async def set(self, key: str, value: str, ttl_s: float | None) -> None:
        self._d[key] = (value, time.time() + ttl_s if ttl_s else None)

    async def incr(self, key: str, amount: float, ttl_s: float) -> float:
        current = float(self._live(key) or 0) + amount
        exp = self._d.get(key, (None, None))[1] or time.time() + ttl_s
        self._d[key] = (repr(current), exp)
        return current

    async def delete(self, key: str) -> None:
        self._d.pop(key, None)


class RedisStore:
    def __init__(self, client: Any, prefix: str = "gw:") -> None:
        self._r = client
        self._p = prefix

    async def get(self, key: str) -> str | None:
        v = await self._r.get(self._p + key)
        if v is None:
            return None
        return v.decode() if isinstance(v, bytes) else str(v)

    async def set(self, key: str, value: str, ttl_s: float | None) -> None:
        if ttl_s:
            await self._r.set(self._p + key, value, px=max(1, int(ttl_s * 1000)))
        else:
            await self._r.set(self._p + key, value)

    async def incr(self, key: str, amount: float, ttl_s: float) -> float:
        k = self._p + key
        pipe = self._r.pipeline()
        pipe.incrbyfloat(k, amount)
        pipe.expire(k, int(ttl_s), nx=True)
        value, _ = await pipe.execute()
        return float(value)

    async def delete(self, key: str) -> None:
        await self._r.delete(self._p + key)


class FallbackStore:
    """Redis first; process memory while Redis is failing."""

    def __init__(self, primary: StateStore, retry_s: float = 30.0) -> None:
        self._primary = primary
        self._memory = MemoryStore()
        self._down_until = 0.0
        self._retry_s = retry_s

    async def _call(self, name: str, *args: Any) -> Any:
        if time.time() >= self._down_until:
            try:
                return await getattr(self._primary, name)(*args)
            except Exception as exc:  # noqa: BLE001 - any Redis failure
                logger.warning("gateway state store down (%s); using memory", type(exc).__name__)
                self._down_until = time.time() + self._retry_s
        return await getattr(self._memory, name)(*args)

    async def get(self, key: str) -> str | None:
        value = await self._call("get", key)
        return None if value is None else str(value)

    async def set(self, key: str, value: str, ttl_s: float | None) -> None:
        await self._call("set", key, value, ttl_s)

    async def incr(self, key: str, amount: float, ttl_s: float) -> float:
        return float(await self._call("incr", key, amount, ttl_s))

    async def delete(self, key: str) -> None:
        await self._call("delete", key)


def _day() -> str:
    return datetime.now(UTC).strftime("%Y%m%d")


def seconds_to_utc_midnight() -> float:
    now = time.time()
    return 86400 - (now % 86400)


class Health:
    def __init__(self, store: StateStore) -> None:
        self.store = store

    async def block(
        self, target_id: str, *, budget_usd: float | None = None, daily_requests: int | None = None
    ) -> Block | None:
        switch = await self.store.get(f"switch:{target_id}")
        if switch in (SWITCH_OFF, SWITCH_PAUSED):
            return Block(switch, None)
        raw = await self.store.get(f"cool:{target_id}")
        if raw:
            data = json.loads(raw)
            if data["until"] > time.time():
                return Block(data["reason"], data["until"])
        if budget_usd is not None:
            spent = float(await self.store.get(f"spend:{_day()}:{target_id}") or 0)
            if spent >= 0.9 * budget_usd:
                return Block("daily_budget", time.time() + seconds_to_utc_midnight())
        if daily_requests is not None:
            used = float(await self.store.get(f"reqs:{_day()}:{target_id}") or 0)
            if used >= 0.9 * daily_requests:
                return Block("daily_requests", time.time() + seconds_to_utc_midnight())
        return None

    async def cool(self, target_id: str, seconds: float, reason: str) -> None:
        seconds = max(1.0, seconds)
        until = time.time() + seconds
        await self.store.set(
            f"cool:{target_id}", json.dumps({"until": until, "reason": reason}), seconds
        )

    async def failure(self, target_id: str) -> None:
        """An error, timeout or empty reply. Three in a minute pause it."""
        n = await self.store.incr(f"fail:{target_id}", 1, FAILURE_WINDOW_S)
        if n >= FAILURES_TO_PAUSE:
            await self.cool(target_id, PAUSE_S, "failing")
            await self.store.delete(f"fail:{target_id}")

    async def count(self, target_id: str, cost_usd: float) -> None:
        ttl = seconds_to_utc_midnight() + 3600
        await self.store.incr(f"reqs:{_day()}:{target_id}", 1, ttl)
        if cost_usd:
            await self.store.incr(f"spend:{_day()}:{target_id}", cost_usd, ttl)

    async def today(self, target_id: str) -> dict[str, float]:
        return {
            "requests": float(await self.store.get(f"reqs:{_day()}:{target_id}") or 0),
            "spend_usd": float(await self.store.get(f"spend:{_day()}:{target_id}") or 0),
        }

    async def switch(self, target_id: str, state: str) -> None:
        if state == SWITCH_ON:
            await self.store.delete(f"switch:{target_id}")
            await self.store.delete(f"cool:{target_id}")
            await self.store.delete(f"fail:{target_id}")
        elif state in (SWITCH_PAUSED, SWITCH_OFF):
            await self.store.set(f"switch:{target_id}", state, None)
        else:
            raise ValueError(f"unknown switch state {state}")
