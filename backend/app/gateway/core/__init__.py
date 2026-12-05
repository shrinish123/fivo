"""Provider-neutral model gateway core.

Imports nothing from the Fivo app. The app plugs in three things when it
builds a :class:`~.router.Gateway`: a state store (health), a usage sink
(ledger) and a key resolver. See ``app/gateway/__init__.py``.
"""

from .errors import (
    BadRequest,
    GatewayError,
    QuotaExhausted,
    RateLimited,
    ToolUseRejected,
    Unavailable,
)
from .types import Attempt, Request, Result, Usage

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
]
