"""Catalogue types: providers, targets (a provider and a model) and routes
(an ordered list of targets per use). The data lives with the app."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

# What a target can do. A route asks for one of these and skips targets
# that can't.
TOOLS = "tools"
CHAT = "chat"
JSON = "json"
VISION = "vision"
AUDIO = "audio"

CUSTOMER_SAFE = "customer_safe"  # paid tier or a provider that does not train on inputs
TEST_ONLY = "test_only"  # free tier that may log or train on inputs
TO_CONFIRM = "to_confirm"


@dataclass(frozen=True)
class Provider:
    id: str
    adapter: str  # "openai_compat" | "anthropic" | "stub"
    base_url: str = ""
    data_use: str = TO_CONFIRM
    # Extra request fields every target of this provider gets.
    extra: dict[str, Any] = field(default_factory=dict)
    # Gemini 3+: every tool call in the current turn must carry the
    # model's thought signature (extra_content.google.thought_signature).
    thought_signatures: bool = False


@dataclass(frozen=True)
class Target:
    id: str  # "provider/short-name"
    provider: str
    model: str
    capabilities: frozenset[str]
    # What Fivo pays now, per 1M tokens (0 on a free tier).
    price_in: float = 0.0
    price_out: float = 0.0
    # The paid list price, per 1M tokens; credits are charged on this.
    # None when not known yet.
    list_in: float | None = None
    list_out: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    no_temperature: bool = False
    timeout_s: float = 60.0
    # Our own daily caps; the target is skipped at 90% of either.
    daily_budget_usd: float | None = None
    daily_requests: int | None = None
    # A provider's other API for this model (e.g. Cloudflare's own /ai/run
    # for Whisper, which its OpenAI-compatible API doesn't serve).
    adapter: str | None = None
    note: str = ""


@dataclass(frozen=True)
class RouteEntry:
    target: str
    # Tried first until this date (exclusive), then in its listed place.
    first_until: date | None = None


@dataclass(frozen=True)
class Route:
    id: str
    needs: str  # a capability
    entries: tuple[RouteEntry, ...]
    time_budget_s: float = 30.0
    max_attempts: int = 4


@dataclass(frozen=True)
class Catalogue:
    providers: dict[str, Provider]
    targets: dict[str, Target]
    routes: dict[str, Route]

    def order(self, route_id: str, today: date) -> list[Target]:
        """The route's targets in the order to try them today."""
        route = self.routes[route_id]
        early = [e for e in route.entries if e.first_until and today < e.first_until]
        rest = [e for e in route.entries if e not in early]
        return [self.targets[e.target] for e in (*early, *rest)]

    def validate(self) -> None:
        for t in self.targets.values():
            if t.provider not in self.providers:
                raise ValueError(f"target {t.id}: unknown provider {t.provider}")
        for r in self.routes.values():
            for e in r.entries:
                found = self.targets.get(e.target)
                if found is None:
                    raise ValueError(f"route {r.id}: unknown target {e.target}")
                if r.needs not in found.capabilities:
                    raise ValueError(f"route {r.id}: {found.id} can't do {r.needs}")


def price(
    target: Target, tokens_in: int | None, tokens_out: int | None
) -> tuple[float, float | None]:
    """(cost, list_cost) in USD for one call."""
    i, o = tokens_in or 0, tokens_out or 0
    cost = (i * target.price_in + o * target.price_out) / 1_000_000
    if target.list_in is None or target.list_out is None:
        return cost, None
    return cost, (i * target.list_in + o * target.list_out) / 1_000_000
