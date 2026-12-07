"""The prompt a voice call's model gets (design D2.5: the voice_call
surface's prompt).

Three parts, rendered fresh for every turn:

- the base prompt for the call's language (./call_prompts): who Fivo is on
  a call, the tools and the rules. English and Hindi have their own; the
  regional languages use the English one under a "speak only <language>"
  rule;
- the brief for the call's kind (./briefs, ``<kind>_<language>.md``): its
  goal and call flow, so one agent runs the daily check-in, the weekly
  review and the due reminder;
- what Fivo knows right now: today's context, and what this call has
  drafted and saved so far. A call's history holds only what was said, so
  this is how the model knows what a "yes" would save.
"""

from __future__ import annotations

from datetime import timedelta
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import languages
from app.agent.tools import calls
from app.models.agent_proposal import AgentProposal

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.voice_call import VoiceCall

HERE = Path(__file__).parent
BRIEFS = HERE / "briefs"
PROMPTS = HERE / "call_prompts"


@cache
def brief(kind: str, language: str) -> str:
    """The brief for a call kind (daily / review / reminder), falling back
    to English."""
    path = BRIEFS / f"{kind}_{language}.md"
    if not path.exists():
        path = BRIEFS / f"{kind}_en.md"
    return path.read_text()


@cache
def _base(language: str) -> str:
    if language == "hi":
        return (PROMPTS / "base_hi.md").read_text()
    english = (PROMPTS / "base_en.md").read_text()
    if language in languages.PROMPT_NAMES:
        name, script = languages.PROMPT_NAMES[language]
        rule = (PROMPTS / "language_rule.md").read_text()
        return rule.replace("<<LANGUAGE>>", name).replace("<<SCRIPT>>", script) + english
    return english


async def _call_state(session: AsyncSession, call: VoiceCall) -> str:
    """What this call has drafted, saved and dropped so far: the record the
    model works from, since its own earlier tool calls aren't in the
    conversation it is sent."""
    from app.models.loan import Loan, LoanPayment, LoanPromise
    from app.models.weekly_goal import WeeklyGoal

    assert call.session_id is not None
    drafts = (
        (
            await session.execute(
                select(AgentProposal)
                .where(
                    AgentProposal.session_id == call.session_id,
                    AgentProposal.kind.in_(calls.SPOKEN_KINDS),
                )
                .order_by(AgentProposal.created_at, AgentProposal.id)
            )
        )
        .scalars()
        .all()
    )
    pending = await calls.pending_drafts(session, call.session_id)
    lines = [
        f"Drafted, NOT saved yet (a clear yes saves them): {calls.readback(pending)}"
        if pending
        else "Nothing is drafted and waiting right now."
    ]
    labels = {"committed": "Saved on this call", "cancelled": "Dropped, not saved"}
    for status, label in labels.items():
        said = [calls.spoken(p) for p in drafts if p.status == status]
        if said:
            lines.append(f"{label}: " + "; ".join(said) + ".")

    paid = (
        await session.execute(
            select(Loan.name, LoanPayment.amount)
            .join(Loan, Loan.id == LoanPayment.loan_id)
            .where(LoanPayment.voice_call_id == call.id)
            .order_by(LoanPayment.created_at)
        )
    ).all()
    if paid:
        lines.append(
            "Marked paid on this call: "
            + "; ".join(f"{name} {calls.money(amount)}" for name, amount in paid)
            + "."
        )
    promised = (
        await session.execute(
            select(Loan.name, LoanPromise.intent)
            .join(Loan, Loan.id == LoanPromise.loan_id)
            .where(LoanPromise.voice_call_id == call.id)
            .order_by(LoanPromise.created_at)
        )
    ).all()
    if promised:
        lines.append(
            "Noted on this call: "
            + "; ".join(f"{name} ({intent.replace('_', ' ')})" for name, intent in promised)
            + "."
        )
    goal = await session.scalar(select(WeeklyGoal.amount).where(WeeklyGoal.call_id == call.id))
    if goal is not None:
        lines.append(f"Weekly goal set on this call: under {calls.money(goal)}.")
    return "\n".join(lines)


async def render(session: AsyncSession, call: VoiceCall, user: User) -> str:
    """The system prompt for one turn of ``call``."""
    from app.services import voice_call_service  # imports the agent's tools

    summary, _opener = await voice_call_service.call_context(session, call, user)
    now = voice_call_service.local_now(user)
    values = {
        "user_name": user.first_name,
        "today": now.strftime("%A, %d %B %Y"),
        "today_iso": now.date().isoformat(),
        "yesterday_iso": (now.date() - timedelta(days=1)).isoformat(),
        "call_brief": brief(call.kind, call.language),
        "today_context": summary,
        "call_state": await _call_state(session, call),
    }
    prompt = _base(call.language)
    # Not str.format: the prompts and briefs hold braces of their own.
    for key, value in values.items():
        prompt = prompt.replace("{" + key + "}", value)
    return prompt
