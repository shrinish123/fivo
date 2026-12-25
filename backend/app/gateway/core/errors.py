"""The gateway's own errors. No provider names in them, so callers never
branch on which provider failed."""

from __future__ import annotations

from datetime import datetime


class GatewayError(Exception):
    """Any model-call failure."""


class RateLimited(GatewayError):
    """Every target in the route is cooling down (or this one is).
    ``retry_at`` is the earliest time one should be free again."""

    def __init__(self, message: str = "rate limited", retry_at: datetime | None = None) -> None:
        super().__init__(message)
        self.retry_at = retry_at


class QuotaExhausted(RateLimited):
    """A daily quota is used up."""


class Unavailable(GatewayError):
    """No target could answer: errors, timeouts, empty replies, or none
    configured."""


class BadRequest(GatewayError):
    """The provider rejected the request itself (a 400). That is our bug,
    so it is not retried on another provider."""


class ToolUseRejected(GatewayError):
    """The provider refused the model's tool call (Groq ``tool_use_failed``).
    ``call`` holds the refused call when the provider returned it; the
    tool's own argument model is the real validator, so it can still run."""

    def __init__(self, message: str, call: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.call = call


class TargetBroken(GatewayError):
    """Internal: this target can't serve anyone right now (bad key, model
    gone). Skip it; try the next."""


class TooLarge(GatewayError):
    """Internal: this request is bigger than the target takes (a free
    tier's per-request token limit). The next target may take it, and the
    target is fine for smaller requests, so nothing is marked down."""


class EmptyReply(GatewayError):
    """Internal: the model returned no text and no tool call, or refused."""
