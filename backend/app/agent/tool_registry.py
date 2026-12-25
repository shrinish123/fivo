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

import json
import uuid
from collections.abc import Awaitable, Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.tools import calls, dated, facts, reads, writes
from app.agent.tools.errors import ToolError
from app.core import local_time
from app.models.user import User
from trustdates import lex, read
from trustdates.read import Line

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
    # Handed the conversation's id (a note kept for this chat).
    needs_session: bool = False
    # Keeps or drops a note the agent reads later (remember, forget): no
    # money changes, but a reply may rightly say it was noted or done.
    notes: bool = False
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
            "Income, expense, net and transaction count for one month "
            "(this month unless one is said). Cheapest way to answer 'how did June go' / 'did I "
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


# --- Kept in mind (chat) ----------------------------------------------------
# Notes, not data: nothing about the user's money changes, so no card.

register(
    ToolSpec(
        name="remember",
        summary=(
            "Keep something in mind for the rest of this chat, when the user corrects "
            "something said earlier, sets an amount aside or states a plan or target, or "
            "gives a rule for your answers ('leave rent out', 'don't count the Amazon "
            "order'). It shows under KEPT IN MIND in every later turn. Not for logging or "
            "changing money: that is a draft."
        ),
        args_model=facts.RememberArgs,
        handler=facts.remember,
        needs_session=True,
        notes=True,
    )
)

register(
    ToolSpec(
        name="forget",
        summary="Drop a KEPT IN MIND fact the user no longer wants kept.",
        args_model=facts.ForgetArgs,
        handler=facts.forget,
        needs_session=True,
        notes=True,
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


@cache
def _takes_dates(model: type[BaseModel]) -> bool:
    """Whether a tool has any date argument: only then can a date the user
    said be carried, or left out."""
    return dated.MARK in json.dumps(model.model_json_schema())


# Drafts that fall back to today with no date: a day in the user's message
# can't just be left out of them. Other drafts (a budget, a spread of a
# saved purchase) take no day of that kind.
_TODAY_BY_DEFAULT = frozenset({"propose_create_transaction", "propose_create_recurring"})
_SPENDING = "propose_create_transaction"


def _dated(name: str, parsed: BaseModel) -> bool:
    """A single spending draft that carries its own date, accepted: its day
    is the model's choice from the user's words, so another day in the
    message ("the trip is on the 25th", "it was due on the 20th") belongs
    to something else. Several items keep the check: one may have lost its
    day."""
    items = getattr(parsed, "items", None)
    return (
        name == _SPENDING
        and isinstance(items, list)
        and len(items) == 1
        and getattr(items[0], "occurred_at", None) is not None
    )


# A refused date: the field, what its draft item holds apart from that
# field and its description, and the refused words.
Refusal = tuple[str, str, tuple[str, ...]]


def _words(value: Any) -> tuple[str, ...]:
    parts = value if isinstance(value, list) else [value]
    return tuple(w for p in parts if isinstance(p, str) for w in lex.words(p))


# Date arguments: the model may move the user's words between them.
_DATE_FIELDS = frozenset(
    {"occurred_at", "spread_from", "start_date", "start_month", "pay_by", "period", "month"}
)


def _rest(item: dict[str, Any], field: str) -> str:
    """What identifies a draft item apart from its dates and description."""
    rest = {k: v for k, v in item.items() if k not in (field, "description", *_DATE_FIELDS)}
    return json.dumps(rest, sort_keys=True, default=str)


def _at(args: Any, path: tuple[str | int, ...]) -> Any:
    for part in path:
        try:
            args = args[part]
        except (KeyError, IndexError, TypeError):
            return None
    return args


def _items(
    value: Any, path: tuple[str | int, ...] = ()
) -> Iterator[tuple[tuple[str | int, ...], dict[str, Any]]]:
    if isinstance(value, dict):
        yield path, value
        for k, v in value.items():
            yield from _items(v, (*path, k))
    elif isinstance(value, list):
        for k, v in enumerate(value):
            yield from _items(v, (*path, k))


def _refusals(exc: ValidationError, args: dict[str, Any], refused: list[Any]) -> set[Refusal]:
    """Each refused date argument, with its item. A field's own error
    points at the field; a model validator's error points at the item,
    whose fields are searched for the refused value."""
    out: set[Refusal] = set()
    for error in exc.errors():
        value, loc = error.get("input"), tuple(error["loc"])
        if isinstance(value, dict):
            for k, v in value.items():
                if v is not None and v in refused:
                    out.add((str(k), _rest(value, str(k)), _words(v)))
        elif loc and value is not None and value in refused:
            item = _at(args, loc[:-1])
            if isinstance(item, dict):
                out.add((str(loc[-1]), _rest(item, str(loc[-1])), _words(value)))
    return out


def _dropped(
    args: dict[str, Any], refused: set[Refusal], lines: list[str], carried: Iterable[str]
) -> Refusal | None:
    """A refusal whose draft item is back without its date. Let go when
    this call carries its words in another field (a month moved from the
    day bought to the month a spread starts), or when the date was made
    up: its words are in none of the user's lines, and their latest line
    has no date words at all."""
    here = {w for said in carried for w in lex.words(said)}
    for _, item in _items(args):
        for refusal in refused:
            field, rest, words = refusal
            if item.get(field) or _rest(item, field) != rest or set(words) <= here:
                continue
            theirs = any(set(words) <= set(lex.words(line)) for line in lines)
            if theirs or not lines or read.has_dates(lines[-1]):
                return refusal
    return None


def _settle(args: dict[str, Any], refused: set[Refusal]) -> None:
    """Drop the refusals a successful call has settled: the same item, now
    with its date."""
    for _, item in _items(args):
        for refusal in list(refused):
            field, rest, _ = refusal
            if item.get(field) and _rest(item, field) == rest:
                refused.discard(refusal)


# Refusals that mean part of the user's phrase couldn't be read: the rest
# of it alone is a different date ("15 tarikh" of "15 tarikh ke baad").
# Words the user gave that aren't dates ("food last month") may be dropped: that
# is the fix the refusal asks for.
_UNREAD = ("can't be read as a date", "sits right next to")
_LOOKUPS = "*lookups"


def _narrowed(accepted: list[str], refused: set[Refusal], lines: list[str]) -> str | None:
    """An accepted lookup phrase that is only part of the user's phrase
    refused earlier this turn, because the rest of it couldn't be read."""
    for said in accepted:
        mine = set(lex.words(said))
        for _, _, words in refused:
            theirs = any(set(words) <= set(lex.words(line)) for line in lines)
            if mine and mine < set(words) and theirs:
                return said
    return None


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
    said: Iterable[str | Line] | None = None,
    refused: dict[str, set[Refusal]] | None = None,
    carried: set[str] | None = None,
) -> dict[str, Any]:
    """Validate args + run the handler. Returns ``{"ok": bool, ...}``.

    ``said`` is every line the user wrote in the conversation, when a model
    filled ``args``. Date arguments are then the user's words, read from
    those lines and resolved by code (``app.agent.tools.dated``). Code that
    builds the arguments itself leaves it out, and plain dates are taken.

    Errors are returned as ``{"ok": False, "error": "..."}`` so the
    planner can see them in the next round and self-correct.

    A tool that isn't registered for ``surface`` doesn't exist there.
    ``session_id`` is the conversation a draft belongs to; ``call`` is the
    call's row, handed to the tools that run only on a call.

    ``refused`` is kept for one turn: for each draft tool, the dates
    refused, with their draft items. The same item tried again without that
    date is refused too, or the draft would fall back to today; the model
    asks instead. A made-up date (words the user never wrote, with no date
    words in their latest line) may be dropped. A call that succeeds with
    the date settles its refusal.
    ``carried`` is every date accepted this turn, in a call that succeeded:
    a day in the user's message must be carried by one of them.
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
    now = datetime.now(await local_time.tz_of(session, user_id))
    lines = None if said is None else list(said)
    dates_said = dated.context(now, lines)
    takes_dates = spec.returns_proposal and _takes_dates(spec.args_model)
    try:
        parsed = spec.args_model.model_validate(args, context=dates_said)
    except ValidationError as exc:  # bubble as data
        if takes_dates and refused is not None and dates_said["refused"]:
            refused.setdefault(name, set()).update(_refusals(exc, args, dates_said["refused"]))
        if not spec.returns_proposal and refused is not None:
            refused.setdefault(_LOOKUPS, set()).update(
                ("", "", _words(raw))
                for raw, why in dates_said.get("refused_why", [])
                if any(m in why for m in _UNREAD)
            )
        return {"ok": False, "error": f"args validation failed: {_why(exc)}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"args validation failed: {exc}"}
    texts = [x.text if isinstance(x, Line) else x for x in lines or ()]
    latest = texts[-1] if texts else None
    accepted = dates_said.get("accepted", [])
    if (
        takes_dates
        and refused is not None
        and _dropped(args, refused.get(name, set()), texts, accepted)
    ):
        return {
            "ok": False,
            "error": (
                "A date the user said for this draft was refused earlier in this turn. Pass "
                "their words for it, or ask them which day they mean; don't leave it out."
            ),
        }
    if (
        not spec.returns_proposal
        and refused is not None
        and (part := _narrowed(accepted, refused.get(_LOOKUPS, set()), texts))
    ):
        return {
            "ok": False,
            "error": (
                f"'{part}' is only part of the user's words for these dates, and the rest "
                "couldn't be read; alone it means different days. Ask the user which days "
                "they mean."
            ),
        }
    if (
        takes_dates
        and name in _TODAY_BY_DEFAULT
        and latest is not None
        and not _dated(name, parsed)
    ):
        passed = [*dates_said.get("accepted", []), *(carried or ())]
        if left := read.left_out(latest, passed, past=name == _SPENDING):
            # A draft with no date is dated today, and a rule with no start
            # starts today: a day in the user's message can't just be left out.
            return {
                "ok": False,
                "error": (
                    f"The user's message says {', '.join(repr(d) for d in left)}, but no date "
                    "argument this turn carries it. If it dates this draft, pass their words "
                    "for it in its field; if it belongs to another request in the message, make "
                    "that call first; if neither, ask the user which day this one is."
                ),
            }

    if surface == VOICE_CALL and spec.for_call is not None:
        parsed = spec.for_call(parsed)

    context: dict[str, Any] = {"session": session, "user_id": user_id}
    if spec.returns_proposal or spec.needs_call or spec.needs_session:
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
    if carried is not None:
        carried.update(dates_said.get("accepted", []))
    if refused is not None and name in refused:
        _settle(args, refused[name])
    if used := dated.resolved(dates_said):
        # What each date argument meant, weekday included: the reply is
        # written from these, never from a date the model worked out.
        result["dates"] = used
    if surface == VOICE_CALL and spec.returns_proposal and session_id is not None:
        # A call confirms in words: the agent needs every unsaved draft,
        # numbered, to read back.
        result = await calls.with_readback(result, session, session_id)
    return result
