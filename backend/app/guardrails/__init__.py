"""Guards that run in code on every turn of the agent core (design D2.6).

- Input: :mod:`rules` decides most messages at once; :mod:`classifier`
  labels the rest with one cheap model call. :mod:`policy` turns the
  verdict into what happens: release the reply, or say a scripted line.
- Output: :mod:`identity` checks each sentence of the reply for model and
  AI-company names; :mod:`write_safety` stops a reply claiming a change
  that was never drafted.

When a guard is unsure, the message goes through: a broken or slow guard
must never silence the agent.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Verdict:
    """What the input check made of one user message."""

    # in_scope | finance_general | meta | off_topic | unsafe | distress
    label: str
    confidence: float
    # rules | classifier | timeout | error
    source: str
    # The rule that decided, for the guard log.
    rule: str | None = None


IN_SCOPE_BY_DEFAULT = "in_scope"
