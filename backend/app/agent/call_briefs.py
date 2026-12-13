"""The prompt a voice call's model gets (design D2.5: the voice_call
surface's prompt).

Three parts, put together for every turn:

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

The first two are read from files once. The third is kept between a
call's turns and worked out again only when something it was built from
has changed (see ``_fingerprint``): add a new fact to it, and add what it
is read from to the fingerprint.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy import String, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import languages
from app.agent.tools import calls
from app.core import local_time
from app.models.agent_proposal import AgentProposal
from trustdates.read import Line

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


async def _ledger(
    session: AsyncSession, call: VoiceCall
) -> tuple[list[AgentProposal], list[str], list[str]]:
    """What this call has done so far: the drafts waiting for a yes, a line
    for each thing saved, and the drafts that were dropped."""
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
    saved: list[str] = []
    committed = [calls.spoken(p) for p in drafts if p.status == "committed"]
    if committed:
        saved.append("Saved on this call: " + "; ".join(committed) + ".")
    paid = (
        await session.execute(
            select(Loan.name, LoanPayment.amount)
            .join(Loan, Loan.id == LoanPayment.loan_id)
            .where(LoanPayment.voice_call_id == call.id)
            .order_by(LoanPayment.created_at)
        )
    ).all()
    if paid:
        saved.append(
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
        saved.append(
            "Noted on this call: "
            + "; ".join(f"{name} ({intent.replace('_', ' ')})" for name, intent in promised)
            + "."
        )
    goal = await session.scalar(select(WeeklyGoal.amount).where(WeeklyGoal.call_id == call.id))
    if goal is not None:
        saved.append(f"Weekly goal set on this call: under {calls.money(goal)}.")
    dropped = [calls.spoken(p) for p in drafts if p.status == "cancelled"]
    return pending, saved, dropped


async def _call_state(session: AsyncSession, call: VoiceCall) -> str:
    """The record the model works from, since its own earlier tool calls
    aren't in the conversation it is sent."""
    pending, saved, dropped = await _ledger(session, call)
    lines = [
        f"Drafted, NOT saved yet (a clear yes saves them): {calls.readback(pending)}"
        if pending
        else "Nothing is drafted and waiting right now."
    ]
    lines += saved
    if dropped:
        lines.append("Dropped, not saved: " + "; ".join(dropped) + ".")
    return "\n".join(lines)


async def claim_cannot_be_true(session: AsyncSession, call: VoiceCall) -> bool:
    """Whether "it's saved", said with no tool behind it this turn, has to
    be false: drafts are still waiting for their yes, or this call has
    saved nothing at all."""
    pending, saved, _dropped = await _ledger(session, call)
    return bool(pending) or not saved


# What a call knows (today's context and its own record), kept between its
# turns: working it out takes two dozen queries, and a caller waits in
# silence for each of them. It is kept with a fingerprint of everything it
# was built from (one query, ``_fingerprint``), and worked out again only
# when that changes: a tool on the call drafted or saved something, an
# expense was added in the app, the day turned over.
KEPT_FOR_S = 3600.0  # only so that finished calls don't pile up


@dataclass(frozen=True)
class _Known:
    fingerprint: str
    today_context: str
    call_state: str
    at: float


_known: dict[uuid.UUID, _Known] = {}


async def _fingerprint(session: AsyncSession, call: VoiceCall, user: User) -> str:
    """Changes whenever anything the call's context or record is built
    from does: a row added, changed or removed in the user's transactions,
    budgets, loans, promises, goals or recurring payments, a draft on this
    call, the user's settings, or the date."""
    from app.models.budget import Budget
    from app.models.loan import Loan, LoanPayment, LoanPromise
    from app.models.recurring import RecurringTransaction
    from app.models.transaction import Transaction
    from app.models.weekly_goal import WeeklyGoal

    def stamp(model: Any, mine: Any) -> Any:
        return (
            select(
                func.concat(
                    func.count(), ":", func.coalesce(cast(func.max(model.updated_at), String), "")
                )
            )
            .where(mine)
            .scalar_subquery()
        )

    of_user = (
        Transaction,
        Budget,
        Loan,
        LoanPayment,
        LoanPromise,
        WeeklyGoal,
        RecurringTransaction,
    )
    row = (
        await session.execute(
            select(
                stamp(AgentProposal, AgentProposal.session_id == call.session_id),
                *(stamp(model, model.user_id == user.id) for model in of_user),
            )
        )
    ).one()
    today = local_time.local_now(user).date().isoformat()
    return "|".join([today, call.kind, str(user.updated_at), *row])


async def _work_out(
    session: AsyncSession, call: VoiceCall, user: User, summary: str | None = None
) -> _Known:
    from app.services import voice_call_service  # imports the agent's tools

    now = time.monotonic()
    for call_id in [k for k, v in _known.items() if now - v.at > KEPT_FOR_S]:
        del _known[call_id]
        _offered.discard(call_id)
    # The fingerprint first: a change made while the rest is read is then
    # caught on the next turn, not missed.
    fingerprint = await _fingerprint(session, call, user)
    if summary is None:
        summary, _opener = await voice_call_service.call_context(session, call, user)
    known = _Known(fingerprint, summary, await _call_state(session, call), now)
    _known[call.id] = known
    return known


# "Yesterday" in each call language, as the agent may pass it.
_YESTERDAY = {
    "hi": ["kal", "कल"],
    "mr": ["काल"],
    "ta": ["நேற்று", "நேத்து"],
    "bn": ["গতকাল", "কাল"],
    "te": ["నిన్న"],
}
# Calls that offered yesterday's spends: the offer stands for the whole
# call, though "Yesterday has nothing logged" goes once the first is saved.
_offered: set[uuid.UUID] = set()


async def offered_dates(session: AsyncSession, call: VoiceCall, user: User) -> list[Line]:
    """Date words the call's own brief puts to the user, written by code:
    when it offers to add yesterday's spends, the user's "haan, auto 100"
    is about yesterday although they never said the word. Worked out
    afresh when this process has no brief for the call (after a restart)."""
    known = _known.get(call.id) or await _work_out(session, call, user)
    if known is not None and "Yesterday has nothing logged" in known.today_context:
        _offered.add(call.id)
    if call.id not in _offered:
        return []
    words = ["yesterday", *_YESTERDAY.get(getattr(call, "language", "en") or "en", [])]
    return [Line(w, past=True) for w in words]  # "kal" here is yesterday, never tomorrow


async def remember(session: AsyncSession, call: VoiceCall, user: User, summary: str) -> None:
    """Keep what the call knows, given its context summary. Called when the
    call is set up, so its first turn doesn't wait for it."""
    await _work_out(session, call, user, summary)


async def render(session: AsyncSession, call: VoiceCall, user: User) -> str:
    """The system prompt for one turn of ``call``."""

    known = _known.get(call.id)
    if known is None or known.fingerprint != await _fingerprint(session, call, user):
        known = await _work_out(session, call, user)
    summary, call_state = known.today_context, known.call_state
    now = local_time.local_now(user)
    values = {
        "user_name": user.first_name,
        "today": now.strftime("%A, %d %B %Y"),
        "call_brief": brief(call.kind, call.language),
        "today_context": summary,
        "call_state": call_state,
    }
    prompt = _base(call.language)
    # Not str.format: the prompts and briefs hold braces of their own.
    for key, value in values.items():
        prompt = prompt.replace("{" + key + "}", value)
    # The same date contract as chat: phrases, checked and resolved by code.
    from app.agent.system_prompt import DATES

    return f"{prompt}\n\n{DATES}"
