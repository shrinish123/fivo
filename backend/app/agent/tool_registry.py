"""Tool registry — name → (args model, handler, returns_proposal).

The agent loop validates incoming tool calls against this registry and
dispatches them. ``returns_proposal=True`` tools are write-paths that
materialize an ``agent_proposals`` row instead of mutating state (added
in P3). For P2 all tools are reads.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.tools import reads, writes


@dataclass(frozen=True)
class ToolSpec:
    """One entry in the registry."""

    name: str
    summary: str
    args_model: type[BaseModel]
    handler: Callable[..., Awaitable[dict[str, Any]]]
    returns_proposal: bool = False


# Populated below at import time. Ordered dict so the catalog renders in
# a stable order — useful when the planner's choice depends on which tool
# is listed first under ambiguous prompts.
REGISTRY: dict[str, ToolSpec] = {}


def register(spec: ToolSpec) -> None:
    if spec.name in REGISTRY:
        raise RuntimeError(f"duplicate tool name: {spec.name}")
    REGISTRY[spec.name] = spec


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
            "pass month='YYYY-MM' to see how a specific (including past) "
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
            "Set compare_to_previous=true for 'vs last month' asks — it "
            "attaches per-category deltas in ONE call, so never run this "
            "tool twice just to compare two windows."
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
            "(YYYY-MM). Cheapest way to answer 'how did June go' / 'did I "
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
            "Draft a one-off transaction (expense or income). Use this "
            "when the user says e.g. 'add 6000 for vinods wedding gift', "
            "'log a 200 coffee', or 'I just spent 1500 at Reliance'. "
            "Returns a proposal_id; frontend renders <TransactionConfirm>."
        ),
        args_model=writes.ProposeCreateTransactionArgs,
        handler=writes.propose_create_transaction,
        returns_proposal=True,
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
            "transaction's budget impact across N months (2-24). Returns "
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
        name="propose_create_budget",
        summary=(
            "Draft a category budget (monthly/quarterly/yearly). Use for "
            "'cap my food spend at 8000 a month'. Fails if an active "
            "budget already exists for that category — read the error and "
            "tell the user instead of retrying."
        ),
        args_model=writes.ProposeCreateBudgetArgs,
        handler=writes.propose_create_budget,
        returns_proposal=True,
    )
)


async def dispatch(
    name: str,
    args: dict[str, Any],
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Validate args + run the handler. Returns ``{"ok": bool, ...}``.

    Errors are returned as ``{"ok": False, "error": "..."}`` so the
    planner can see them in the next round and self-correct.

    ``session_id`` is passed only to write tools (they persist an
    ``agent_proposals`` row tied to the chat session). Reads ignore it.
    """
    spec = REGISTRY.get(name)
    if spec is None:
        return {
            "ok": False,
            "error": (f"unknown tool '{name}'. valid tools: {', '.join(REGISTRY.keys())}"),
        }
    try:
        parsed = spec.args_model.model_validate(args)
    except Exception as exc:  # pydantic ValidationError — bubble as data
        return {"ok": False, "error": f"args validation failed: {exc}"}

    try:
        if spec.returns_proposal:
            if session_id is None:
                return {
                    "ok": False,
                    "error": (f"tool '{name}' is a write proposal but no session_id was provided"),
                }
            result = await spec.handler(
                parsed, session=session, user_id=user_id, session_id=session_id
            )
        else:
            result = await spec.handler(parsed, session=session, user_id=user_id)
    except Exception as exc:  # noqa: BLE001 — tool errors must not crash the loop
        return {"ok": False, "error": f"tool '{name}' raised: {exc}"}

    # Some handlers (e.g. write tools that hit a soft-error early like "no
    # active account") return their own {ok: False}. Pass through.
    if result.get("ok") is False:
        return result
    return {"ok": True, **result}
