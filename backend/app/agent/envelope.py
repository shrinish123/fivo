"""Planning-turn envelope schema.

The planning model is forced into JSON mode and must emit exactly one
:class:`Envelope`. We validate with pydantic; on ValidationError the
planning loop re-prompts with the error appended (up to 2 retries — see
``agent_service.run_turn``).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

ProposalKind = Literal["distribute", "recurring", "audit", "transaction", "budget"]


class ToolCall(BaseModel):
    """One tool the planner wants run this round."""

    name: str = Field(..., min_length=1, max_length=64)
    args: dict[str, Any] = Field(default_factory=dict)


class Proposal(BaseModel):
    """A write-proposal carried back to the frontend as a confirmation card.

    `kind` selects which ``<*Confirm>`` component renders. ``payload`` is the
    pre-filled card state — exact shape varies per kind, validated by the
    matching proposal-args model in ``agent/tools/writes.py`` (P3+).
    """

    kind: ProposalKind
    payload: dict[str, Any]


class Envelope(BaseModel):
    """Single planning-turn output.

    Rules enforced by ``check_consistency``:
    - non-empty ``tools`` ⇒ ``final`` must be False (the loop continues).
    - non-null ``proposal`` ⇒ ``final`` must be True (this is the final turn).
    - non-final turns require ``step_summary`` so the UI has a label for
      the tool-card stripe.
    """

    thought: str = Field(default="", max_length=600)
    tools: list[ToolCall] = Field(default_factory=list)
    proposal: Proposal | None = None
    step_summary: str = Field(default="", max_length=160)
    final: bool = False

    @model_validator(mode="after")
    def check_consistency(self) -> Envelope:
        if self.tools and self.final:
            raise ValueError(
                "envelope has tools[] but final=true — set final=false to "
                "run them; or emit final=true with tools=[] to stop."
            )
        if self.proposal and not self.final:
            raise ValueError(
                "envelope has a proposal but final=false — proposals are "
                "only allowed on the final turn."
            )
        if not self.final and not self.step_summary:
            raise ValueError(
                "non-final envelopes require a step_summary for the UI tool-card stripe."
            )
        return self
