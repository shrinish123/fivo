"""The tool registry: every tool the agent can call, on any surface.

One entry per tool: its name, what it's for, its arguments, and the code
that runs it. An entry also says where the tool may run (chat, a voice
call or both) and whether it changes anything: a draft the user confirms
(``returns_proposal``) or a save made at once (``commits``).

``dispatch`` checks a call against the entry and runs it. Chat reaches it
through the agent core; a voice call reaches it through the endpoints
Bolna calls (app/api/voice_agent.py).
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.tools import calls, reads, when, writes
from app.agent.tools.errors import ToolError
from app.core import local_time
from app.models.user import User

if TYPE_CHECKING:
    from app.models.voice_call import VoiceCall

# Surfaces a tool may run on.
CHAT = "chat"
VOICE_CALL = "voice_call"
_CHAT_ONLY = frozenset({CHAT})
_CALL_ONLY = frozenset({VOICE_CALL})
_EVERYWHERE = frozenset({CHAT, VOICE_CALL})


@dataclass(frozen=True)
class ToolSpec:
    """One entry in the registry."""

    name: str
    summary: str
    args_model: type[BaseModel]
    handler: Callable[..., Awaitable[dict[str, Any]]]
    # Drafts a change the user confirms: a card's Save in chat, a spoken
    # yes and then confirm_proposals on a call.
    returns_proposal: bool = False
    # Changes something at once, with no draft of its own.
    commits: bool = False
    surfaces: frozenset[str] = _CHAT_ONLY
    # On a call, the tool runs only while this setting of the user's is on:
    # (the User field, what to tell them when it's off).
    call_setting: tuple[str, str] | None = None
    # Applied to the arguments on a call, where a default differs.
    for_call: Callable[[Any], Any] | None = None

    @property
    def writes(self) -> bool:
        return self.returns_proposal or self.commits

    @property
    def needs_call(self) -> bool:
        """Runs only on a call, and is handed the call's row."""
        return self.surfaces == _CALL_ONLY


# Populated below at import time. Ordered dict so the catalog renders in
# a stable order — useful when the planner's choice depends on which tool
# is listed first under ambiguous prompts.
REGISTRY: dict[str, ToolSpec] = {}


def register(spec: ToolSpec) -> None:
    if spec.name in REGISTRY:
        raise RuntimeError(f"duplicate tool name: {spec.name}")
    REGISTRY[spec.name] = spec


def on_surface(surface: str) -> list[str]:
    """The tools that may run on a surface, in registry order."""
    return [name for name, spec in REGISTRY.items() if surface in spec.surfaces]


def drafts_in(result: dict[str, Any]) -> list[dict[str, Any]]:
    """The drafts a tool result made, each ``{proposal_id, kind, payload}``:
    most draft tools make one, propose_create_transaction one per item."""
    if not result.get("ok"):
        return []
    if result.get("proposals"):
        return list(result["proposals"])
    return [result] if result.get("proposal_id") else []


# --- Reads (no confirmation) ------------------------------------------------

register(
    ToolSpec(
        name="list_transactions",
        summary=(
            "List the user's transactions in a date range. Optional "
            "filters: merchant substring, category name, min/max amount, "
            "limit (default 20, max 50)."
        ),
        args_model=reads.ListTransactionsArgs,
        handler=reads.list_transactions,
    )
)

register(
    ToolSpec(
        name="get_transaction",
        summary=(
            "Fetch one transaction by id. Returns merchant, amount, type, "
            "category, occurred_at, description, and any distribution plan."
        ),
        args_model=reads.GetTransactionArgs,
        handler=reads.get_transaction,
    )
)

register(
    ToolSpec(
        name="list_recurring",
        summary=(
            "List the user's recurring transaction rules. Optional "
            "status='active' or 'paused' filter."
        ),
        args_model=reads.ListRecurringArgs,
        handler=reads.list_recurring,
    )
)

register(
    ToolSpec(
        name="list_budgets",
        summary=(
            "Budgets with utilization: allocated, actual spent, remaining, "
            "percentage_used, status. Start here for any question about a "
            "budget, including why one is nearly used up or over. "
            "Defaults to the live current period; "
            "pass a month to see how a specific (including past) "
            "month landed."
        ),
        args_model=reads.ListBudgetsArgs,
        handler=reads.list_budgets,
    )
)

register(
    ToolSpec(
        name="list_accounts",
        summary=(
            "Active accounts with current balances. Use this before "
            "answering 'how much do I have' / 'what's my balance' questions."
        ),
        args_model=reads.ListAccountsArgs,
        handler=reads.list_accounts,
    )
)

register(
    ToolSpec(
        name="category_breakdown",
        summary=(
            "Spend (or income) grouped by category over a date range. "
            "Use this for 'where did my money go' / 'top categories' asks. "
            "Set compare_to_previous=true for 'vs last month' / 'vs last "
            "week' asks — it attaches per-category deltas in ONE call, so "
            "never run this tool twice just to compare two windows. "
            "`items` are the categories, biggest first; `rest` is the sum "
            "of the smaller ones left out, not a category."
        ),
        args_model=reads.CategoryBreakdownArgs,
        handler=reads.category_breakdown,
    )
)

register(
    ToolSpec(
        name="spending_trend",
        summary=(
            "Trailing N-month income/expense/net series. Use for "
            "'spending trend' / 'how am I doing month-over-month' asks."
        ),
        args_model=reads.SpendingTrendArgs,
        handler=reads.spending_trend,
    )
)

register(
    ToolSpec(
        name="search_merchants",
        summary=(
            "Resolve a fuzzy merchant reference. Returns distinct merchant "
            "names that contain the query substring. Use this before "
            "filtering transactions by merchant when the user says e.g. "
            "'MacBook' (likely 'Apple Store') or 'coffee'."
        ),
        args_model=reads.SearchMerchantsArgs,
        handler=reads.search_merchants,
    )
)

register(
    ToolSpec(
        name="monthly_summary",
        summary=(
            "Income, expense, net and transaction count for one month. "
            "Cheapest way to answer 'how did June go' / 'did I "
            "save anything last month' — don't scan transactions for this."
        ),
        args_model=reads.MonthlySummaryArgs,
        handler=reads.monthly_summary,
    )
)

register(
    ToolSpec(
        name="budget_contributions",
        summary=(
            "Every transaction slice behind ONE budget bar in one month. "
            "Use after list_budgets shows a budget over/near its limit and "
            "the user asks why. Distributed purchases report only the "
            "slice landing in that month, alongside the full source amount."
        ),
        args_model=reads.BudgetContributionsArgs,
        handler=reads.budget_contributions,
    )
)

register(
    ToolSpec(
        name="list_categories",
        summary=(
            "All category names available to the user (their own plus the "
            "shared defaults). Call this when a category filter or a "
            "propose_* category hint failed to resolve, or when the user "
            "asks what categories exist."
        ),
        args_model=reads.ListCategoriesArgs,
        handler=reads.list_categories,
    )
)

register(
    ToolSpec(
        name="list_insights",
        summary=(
            "Insights the nightly engine already generated for this user "
            "(title, description, impact, category). Read-only — it never "
            "generates new ones. Empty list means nothing flagged yet; say "
            "that rather than inventing an observation."
        ),
        args_model=reads.ListInsightsArgs,
        handler=reads.list_insights,
    )
)

register(
    ToolSpec(
        name="prepare_export",
        summary=(
            "Produce a download link for a transactions CSV or a monthly "
            "summary PDF. Returns a descriptor the UI renders as a "
            "download button — it does NOT return the file contents, so "
            "never try to read or summarize the export itself."
        ),
        args_model=reads.PrepareExportArgs,
        handler=reads.prepare_export,
    )
)


# --- Writes (proposal-only — user must confirm via card) --------------------

register(
    ToolSpec(
        name="propose_create_transaction",
        summary=(
            "Draft one-off transactions (expenses or income), one draft per "
            "item. Use this when the user says e.g. 'add 6000 for vinods "
            "wedding gift', 'log a 200 coffee', or 'auto 240 and chai 30'. "
            "Send every item from the user's message in one call. A new "
            "purchase the user wants counted over several months ('add my "
            "60000 laptop, spread over 12 months') is this tool too, with "
            "spread_months on the item: one draft adds it and spreads it."
        ),
        args_model=writes.ProposeCreateTransactionArgs,
        handler=writes.propose_create_transaction,
        returns_proposal=True,
        surfaces=_EVERYWHERE,
        for_call=writes.paid_by_upi_unless_said,
    )
)

register(
    ToolSpec(
        name="propose_create_recurring",
        summary=(
            "Draft a recurring transaction rule. Returns a proposal_id; the "
            "frontend renders a <RecurringConfirm> card with the payload "
            "pre-filled. User edits + clicks Save to commit. Use this when "
            "the user says e.g. 'set rent of 28000 as recurring monthly'."
        ),
        args_model=writes.ProposeCreateRecurringArgs,
        handler=writes.propose_create_recurring,
        returns_proposal=True,
    )
)

register(
    ToolSpec(
        name="propose_distribute_transaction",
        summary=(
            "Draft a distribution plan that spreads one big-ticket "
            "transaction's budget impact across N months (2-24). For a "
            "transaction that is already saved (look it up for its id); a "
            "new purchase is spread as it is added, with "
            "propose_create_transaction's spread_months. Returns "
            "a proposal_id; the frontend renders a <DistributeConfirm> "
            "card and mirrors the plan in the Workspace pane. Use this "
            "when the user says e.g. 'spread my MacBook over 6 months' "
            "or 'distribute my vacation across June-September'."
        ),
        args_model=writes.ProposeDistributeTransactionArgs,
        handler=writes.propose_distribute_transaction,
        returns_proposal=True,
    )
)

register(
    ToolSpec(
        name="propose_pause_recurring",
        summary=(
            "Draft a batch pause for one or more recurring rules. Use "
            "list_recurring(include_usage=true) first to identify stale "
            "rules. Frontend renders an <AuditConfirm> card with all rules "
            "pre-checked; user unchecks any they want to keep + Saves."
        ),
        args_model=writes.ProposeBatchRecurringArgs,
        handler=writes.propose_pause_recurring,
        returns_proposal=True,
    )
)

register(
    ToolSpec(
        name="propose_cancel_recurring",
        summary=(
            "Draft a batch cancel (deletion) for one or more recurring "
            "rules. Same checkbox UX as propose_pause_recurring. Use when "
            "the user explicitly wants the rule gone, not just paused."
        ),
        args_model=writes.ProposeBatchRecurringArgs,
        handler=writes.propose_cancel_recurring,
        returns_proposal=True,
    )
)

register(
    ToolSpec(
        name="propose_update_transaction",
        summary=(
            "Draft an edit to an EXISTING transaction — wrong amount, "
            "wrong merchant, missing category. Pass only the fields that "
            "change; the rest are seeded from the current row. Get the "
            "transaction_id from list_transactions or search_merchants "
            "first — never guess one."
        ),
        args_model=writes.ProposeUpdateTransactionArgs,
        handler=writes.propose_update_transaction,
        returns_proposal=True,
    )
)

register(
    ToolSpec(
        name="propose_delete_transaction",
        summary=(
            "Draft the deletion of one transaction. Use only when the user "
            "clearly wants the record gone (duplicate entry, logged by "
            "mistake) — for a wrong value prefer propose_update_transaction."
        ),
        args_model=writes.ProposeDeleteTransactionArgs,
        handler=writes.propose_delete_transaction,
        returns_proposal=True,
    )
)

register(
    ToolSpec(
        name="propose_update_recurring",
        summary=(
            "Draft an amendment to an existing recurring rule — a rent "
            "hike, a subscription price change, monthly→yearly billing. "
            "The rule keeps running with the new terms. To stop it "
            "entirely use propose_pause_recurring / propose_cancel_recurring."
        ),
        args_model=writes.ProposeUpdateRecurringArgs,
        handler=writes.propose_update_recurring,
        returns_proposal=True,
    )
)

register(
    ToolSpec(
        name="propose_clear_distribution",
        summary=(
            "Draft an undo of a distribution: the full amount snaps back "
            "to the transaction's own month. Use when the user wants to "
            "walk back a spread, e.g. 'never mind, put the MacBook back "
            "in April'."
        ),
        args_model=writes.ProposeClearDistributionArgs,
        handler=writes.propose_clear_distribution,
        returns_proposal=True,
    )
)

register(
    ToolSpec(
        name="propose_set_budget",
        summary=(
            "Draft a budget: a new one, or a new amount for the one a "
            "category already has. Use for 'cap my food spend at 8000 a "
            "month' or 'raise my food budget to 9000'. Leave the category "
            "out for the overall budget across every category."
        ),
        args_model=writes.ProposeSetBudgetArgs,
        handler=writes.propose_set_budget,
        returns_proposal=True,
        surfaces=_EVERYWHERE,
        call_setting=(
            "call_budget_edits",
            "Changing budgets on calls is off. They can turn it on in Settings, Fivo calls.",
        ),
    )
)


# --- Voice calls only -------------------------------------------------------
# No card to tap on a call: the agent reads back and saves after a spoken yes.

register(
    ToolSpec(
        name="set_merchant_category",
        summary=(
            "Set the category a merchant's transactions go under from now on "
            "('put Swiggy under Food', 'Uber is always Transport'), or drop "
            "that rule. Saves at once, with no card. Earlier transactions "
            "are not changed."
        ),
        args_model=writes.SetMerchantCategoryArgs,
        handler=writes.set_merchant_category,
        commits=True,
    )
)

register(
    ToolSpec(
        name="confirm_proposals",
        summary=(
            "Save drafts. Call ONLY after the user clearly said yes to the "
            "read-back. Leave numbers empty to save every draft."
        ),
        args_model=calls.DraftNumbersArgs,
        handler=calls.confirm_proposals,
        commits=True,
        surfaces=_CALL_ONLY,
    )
)

register(
    ToolSpec(
        name="discard_proposals",
        summary=(
            "Drop drafts, when the user corrects or removes an item. Use the "
            "numbers from the latest read-back; for a correction, draft the "
            "right item again afterwards."
        ),
        args_model=calls.DraftNumbersArgs,
        handler=calls.discard_proposals,
        commits=True,
        surfaces=_CALL_ONLY,
    )
)

register(
    ToolSpec(
        name="spending_summary",
        summary=(
            "How much the user spent and on what, today, this week or this "
            "month, with any budget near or over its limit."
        ),
        args_model=calls.SpendingSummaryArgs,
        handler=calls.spending_summary,
        surfaces=_CALL_ONLY,
    )
)

register(
    ToolSpec(
        name="mark_due_paid",
        summary=(
            "Mark a loan EMI or credit-card bill paid, after you read it back "
            "and the user said yes."
        ),
        args_model=calls.MarkDuePaidArgs,
        handler=calls.mark_due_paid,
        commits=True,
        surfaces=_CALL_ONLY,
    )
)

register(
    ToolSpec(
        name="record_promise",
        summary=(
            "Save what the user says they'll do about a loan EMI or card bill "
            "that isn't paid yet: will_pay (and by when), partial (how much), "
            "or cannot (why)."
        ),
        args_model=calls.RecordPromiseArgs,
        handler=calls.record_promise,
        commits=True,
        surfaces=_CALL_ONLY,
    )
)

register(
    ToolSpec(
        name="set_weekly_goal",
        summary=(
            "On the weekly review: save the spending goal the user agreed to "
            "for the next seven days, once they've said yes to a category and "
            "an amount."
        ),
        args_model=calls.SetWeeklyGoalArgs,
        handler=calls.set_weekly_goal,
        commits=True,
        surfaces=_CALL_ONLY,
    )
)


# The dates a draft is about, which a call's read-back prints and a
# corrected draft copies. Not its schedule: the months a spread runs
# through are not starts anyone chose.
_DRAFT_DATES = ("occurred_at", "start_month", "start_date")


def _draft_dates(payload: Any, zone: ZoneInfo, found: set[str]) -> None:
    if isinstance(payload, dict):
        for key, value in payload.items():
            if key in _DRAFT_DATES and re.match(r"(?:19|20)\d{2}-\d{2}-\d{2}", str(value)):
                day = str(value)[:10]
                if len(str(value)) > 10:
                    # A moment is stored in UTC; its day is the user's own
                    # (01:00 in India is the evening before in UTC).
                    try:
                        moment = datetime.fromisoformat(str(value))
                    except ValueError:
                        continue
                    if moment.tzinfo is not None:
                        day = moment.astimezone(zone).date().isoformat()
                found.add(day)
                if key == "start_month":
                    found.add(day[:7])  # the read-back prints a spread's start as its month
            elif key != "schedule":
                _draft_dates(value, zone, found)
    elif isinstance(payload, list):
        for item in payload:
            _draft_dates(item, zone, found)


async def _dates_in_drafts(
    session: AsyncSession, session_id: uuid.UUID, zone: ZoneInfo
) -> frozenset[str]:
    """The dates this conversation's drafts are about, as the ISO day and
    the ISO month the tools print. Only these exact dates, not their
    years: a year alone would let the model pick any day in it."""
    from app.models.agent_proposal import AgentProposal

    payloads = (
        await session.execute(
            select(AgentProposal.payload).where(AgentProposal.session_id == session_id)
        )
    ).scalars()
    found: set[str] = set()
    for payload in payloads:
        _draft_dates(payload, zone, found)
    return frozenset(found)


def _why(exc: ValidationError) -> str:
    """One line per bad argument, in words the model can act on."""
    lines = []
    for error in exc.errors():
        where = ".".join(str(part) for part in error["loc"])
        what = error["msg"].removeprefix("Value error, ")
        lines.append(f"{where}: {what}" if where else what)
    return "; ".join(lines)


async def dispatch(
    name: str,
    args: dict[str, Any],
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID | None = None,
    surface: str = CHAT,
    call: VoiceCall | None = None,
    said: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Validate args + run the handler. Returns ``{"ok": bool, ...}``.

    ``said`` is every line the user wrote in the conversation, when it is
    a model filling ``args``: a date argument may then carry a year only
    if the user said it (see :mod:`app.agent.dates`). Code that builds the
    arguments itself leaves it out, and any date is taken.

    Errors are returned as ``{"ok": False, "error": "..."}`` so the
    planner can see them in the next round and self-correct.

    A tool that isn't registered for ``surface`` doesn't exist there.
    ``session_id`` is the conversation a draft belongs to; ``call`` is the
    call's row, handed to the tools that run only on a call.
    """
    spec = REGISTRY.get(name)
    if spec is None or surface not in spec.surfaces:
        return {
            "ok": False,
            "error": f"unknown tool '{name}'. valid tools: {', '.join(on_surface(surface))}",
        }
    if surface == VOICE_CALL and spec.call_setting is not None:
        setting, when_off = spec.call_setting
        user = await session.get(User, user_id)
        if user is None or not getattr(user, setting):
            return {"ok": False, "error": when_off}
    # Date arguments are the user's words; they become dates here, in the
    # user's own timezone.
    dates_said = when.context(datetime.now(await local_time.tz_of(session, user_id)), said)
    try:
        try:
            parsed = spec.args_model.model_validate(args, context=dates_said)
        except ValidationError as exc:
            if said is None or session_id is None or "year the user didn't say" not in str(exc):
                raise
            # A date from a draft made earlier in this conversation was
            # resolved by code, and the tools print it back ("spread_from:
            # 2027-01" on a call's read-back). Copying it into a corrected
            # draft isn't the model picking a year.
            drafted = await _dates_in_drafts(
                session, session_id, await local_time.tz_of(session, user_id)
            )
            if not drafted:
                raise
            dates_said = when.context(dates_said["said"].now, said, drafted)
            parsed = spec.args_model.model_validate(args, context=dates_said)
    except ValidationError as exc:  # bubble as data
        return {"ok": False, "error": f"args validation failed: {_why(exc)}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"args validation failed: {exc}"}

    if surface == VOICE_CALL and spec.for_call is not None:
        parsed = spec.for_call(parsed)

    context: dict[str, Any] = {"session": session, "user_id": user_id}
    if spec.returns_proposal or spec.needs_call:
        if session_id is None:
            return {
                "ok": False,
                "error": f"tool '{name}' needs a conversation but no session_id was provided",
            }
        context["session_id"] = session_id
    if spec.needs_call:
        if call is None:
            return {"ok": False, "error": f"tool '{name}' runs only on a call"}
        context["call"] = call

    try:
        result = await spec.handler(parsed, **context)
    except ToolError as exc:  # the message is meant for the user
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 — tool errors must not crash the loop
        return {"ok": False, "error": f"tool '{name}' raised: {exc}"}

    # Some handlers (e.g. write tools that hit a soft-error early like "no
    # active account") return their own {ok: False}. Pass through.
    if result.get("ok") is False:
        return result
    result = {"ok": True, **result}
    if used := when.resolved(dates_said):
        # What each date argument meant, weekday included: the reply is
        # written from these, not from a date the model worked out.
        result["dates"] = used
    if surface == VOICE_CALL and spec.returns_proposal and session_id is not None:
        # A call confirms in words: the agent needs every unsaved draft,
        # numbered, to read back.
        result = await calls.with_readback(result, session, session_id)
    return result
