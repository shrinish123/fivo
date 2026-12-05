"""Adapters turn a :class:`~..types.Request` into one provider call.

Each adapter exposes ``stream`` (an async iterator of ``("text", str)``
events that ends with ``("end", AdapterEnd)``) and ``complete``; the
OpenAI-compatible one also has ``transcribe``. They raise the gateway's
errors only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..types import Usage


@dataclass
class AdapterEnd:
    text: str = ""
    tool_calls: list[dict[str, str]] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    finish: str = "stop"
    headers: dict[str, str] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)
