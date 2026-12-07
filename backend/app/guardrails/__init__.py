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

import logging
from dataclasses import dataclass

# One line per turn (the verdict and what was done about it) and one per
# sentence the identity filter swaps. The app doesn't configure logging,
# so INFO from an ordinary logger is dropped; this one writes its own.
log = logging.getLogger("fivo.guard")
if not log.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(_handler)
    log.setLevel(logging.INFO)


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
