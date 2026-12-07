"""Request and response shapes. Messages and tools use the OpenAI chat
format inside Fivo; adapters translate for other providers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Request:
    route: str
    messages: list[dict[str, Any]]
    tools: list[dict[str, Any]] | None = None
    tool_choice: str = "auto"
    stream: bool = False
    max_output_tokens: int | None = None
    temperature: float | None = None
    json_mode: bool = False
    user_id: str | None = None
    surface: str | None = None
    turn_id: str | None = None
    # A target id to try first: the one that answered earlier in the same
    # turn, a user's choice, or an eval pinning one target.
    prefer: str | None = None
    # Only this target (evals). Fails rather than falling over.
    pin: str | None = None
    time_budget_s: float | None = None
    # The caller has not shown any streamed text yet (it holds the reply
    # back for a check), so a failure mid-stream may still fail over. The
    # router then sends a ("reset", None) event first.
    failover_after_text: bool = False
    # Audio transcription only.
    audio: tuple[str, bytes, str] | None = None  # (filename, bytes, content type)
    language: str | None = None


@dataclass
class Usage:
    tokens_in: int | None = None
    tokens_out: int | None = None
    tokens_reasoning: int | None = None


@dataclass
class Attempt:
    target: str
    provider: str
    model: str
    attempt: int
    # ok, rate_limited, quota, timeout, error, empty, bad_request, tool_use_recovered,
    # abandoned (the caller stopped reading; tokens are estimated)
    outcome: str
    latency_ms: int
    first_token_ms: int | None = None
    usage: Usage = field(default_factory=Usage)
    cost: float = 0.0
    list_cost: float | None = None
    error: str | None = None


@dataclass
class Result:
    text: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    target: str = ""
    attempts: list[Attempt] = field(default_factory=list)
    cost: float = 0.0
    finish: str = "stop"  # stop, tool_calls, length
    # Audio transcription extras.
    extra: dict[str, Any] = field(default_factory=dict)
