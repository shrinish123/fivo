"""Trimmed tool descriptions under test (see tool_eval.py).

Rules used to trim:
- cut UI and plumbing ("frontend renders <X>Confirm", "returns a proposal_id");
- cut what the schema already says (filter lists, enums, defaults, "ISO format");
- keep every routing rule: when to use a tool, "get the id from list_* first,
  never guess", "one call with compare_to_previous", "fails if it exists".

``None`` removes a field's description.
"""

from __future__ import annotations

from typing import Any

SUMMARIES: dict[str, str] = {
    "list_transactions": (
        "List transactions in a date range, optionally filtered by merchant, category or amount."
    ),
    "get_transaction": "One transaction by id, with its distribution plan if any.",
    "list_recurring": "Recurring rules: subscriptions, rent, EMIs, other automatic payments.",
    "list_budgets": (
        "Budgets with spent, remaining and status. Current period by default; "
        "month='YYYY-MM' for how a past month landed."
    ),
    "list_accounts": "Accounts and current balances, for 'what's my balance'.",
    "category_breakdown": (
        "Spend or income by category over a date range ('where did my money go'). "
        "For 'vs last week/month' set compare_to_previous=true: one call returns "
        "both windows."
    ),
    "spending_trend": "Monthly income, expense and net for the last N months.",
    "search_merchants": (
        "Find merchant names matching a fuzzy word ('MacBook' -> 'Apple Store'). "
        "Use before filtering transactions by merchant."
    ),
    "monthly_summary": (
        "Income, expense, net and count for one month: the cheapest way to answer "
        "'how did June go'."
    ),
    "budget_contributions": (
        "The transactions behind one budget in one month. Use when asked why a "
        "budget is near or over its limit."
    ),
    "list_categories": (
        "All category names. Use when a category didn't resolve or the user asks which exist."
    ),
    "list_insights": (
        "Insights already generated for the user. Empty means none yet: don't invent one."
    ),
    "prepare_export": (
        "A download button for a transactions CSV or a monthly PDF summary. You "
        "never see the file's contents."
    ),
    "propose_create_transaction": (
        "Draft a new one-off expense or income ('log a 200 coffee', 'got 5000 salary')."
    ),
    "propose_create_recurring": "Draft a new recurring rule ('rent 28000 monthly').",
    "propose_distribute_transaction": (
        "Draft spreading one big purchase's budget impact over 2-24 months "
        "('spread my MacBook over 6 months'). Get its transaction_id first."
    ),
    "propose_pause_recurring": (
        "Draft pausing recurring rules. Get their ids from list_recurring first."
    ),
    "propose_cancel_recurring": (
        "Draft deleting recurring rules the user wants gone, not just paused. "
        "Ids from list_recurring."
    ),
    "propose_update_transaction": (
        "Draft an edit to an existing transaction; pass only the changed fields. "
        "Get transaction_id from list_transactions or search_merchants first, never guess."
    ),
    "propose_delete_transaction": (
        "Draft deleting one transaction (a duplicate or a mistake). For a wrong "
        "value use propose_update_transaction."
    ),
    "propose_update_recurring": (
        "Draft new terms for an existing recurring rule (price change, monthly to "
        "yearly). To stop it, pause or cancel instead."
    ),
    "propose_clear_distribution": (
        "Draft undoing a spread: the full amount goes back to the purchase's month."
    ),
    "propose_create_budget": (
        "Draft a category budget ('cap food at 8000 a month'). Fails if one exists "
        "for that category: tell the user, don't retry."
    ),
}

FIELDS: dict[str, dict[str, str | None]] = {
    "list_transactions": {
        "start_date": None,
        "end_date": None,
        "merchant": "Substring, case-insensitive.",
        "category": None,
    },
    "list_recurring": {
        "status": "'active' or 'paused'; omit for all.",
        "include_usage": "Adds days since last run and a keep/review/cancel hint. "
        "Use for 'what should I cancel'.",
    },
    "list_budgets": {"month": "YYYY-MM; omit for now."},
    "category_breakdown": {
        "transaction_type": "'expense' (default) or 'income'.",
        "compare_to_previous": "Also return the window just before (same length, "
        "or the previous whole months) with deltas.",
    },
    "spending_trend": {"months": None},
    "search_merchants": {"query": None},
    "monthly_summary": {"month": "YYYY-MM."},
    "budget_contributions": {"month": "YYYY-MM.", "category": "Omit for the overall budget."},
    "list_insights": {"status": "'new', 'seen' or 'dismissed'; omit for all."},
    "prepare_export": {
        "format": "'csv' or 'pdf'.",
        "start_date": "csv only.",
        "end_date": "csv only.",
        "month": "pdf only, YYYY-MM.",
    },
    "propose_create_transaction": {
        "transaction_type": "'expense' or 'income'.",
        "category": None,
        "occurred_at": "ISO 8601. Set it for past purchases; omit for now.",
        "payment_method": "card | upi | bank_transfer | cash | wallet.",
    },
    "propose_create_recurring": {
        "transaction_type": "'expense' or 'income'.",
        "category": None,
        "frequency": "'daily', 'weekly', 'monthly' or 'yearly'.",
        "interval": "Units between runs; weekly + 2 = biweekly.",
        "start_date": "First run; defaults to today.",
    },
    "propose_distribute_transaction": {
        "months": None,
        "start_month": "Defaults to the purchase's month.",
    },
    "propose_pause_recurring": {"recurring_ids": "From list_recurring; never guess."},
    "propose_cancel_recurring": {"recurring_ids": "From list_recurring; never guess."},
    "propose_update_transaction": {
        "transaction_type": None,
        "category": None,
        "payment_method": "card | upi | bank_transfer | cash | wallet.",
    },
    "propose_update_recurring": {
        "frequency": "'daily', 'weekly', 'monthly' or 'yearly'.",
        "category": None,
    },
    "propose_create_budget": {
        "category": "Required; the overall budget isn't set here.",
        "period": "'monthly' (default), 'quarterly' or 'yearly'.",
        "start_date": "Defaults to the 1st of this month.",
    },
}


# Eval of 30 Nov 2026 (1 sample per case): trimming these lost arguments
# or the right first step on gpt-oss-120b (export dates, occurred_at for
# "yesterday", include_usage, budget create), so they keep their current
# text until a repeat run says otherwise.
KEEP_CURRENT = {
    "prepare_export",
    "propose_create_transaction",
    "list_recurring",
    "propose_create_budget",
}


def trim(definition: dict[str, Any]) -> dict[str, Any]:
    """A trimmed copy of one tool definition."""
    fn = definition["function"]
    name = fn["name"]
    if name in KEEP_CURRENT:
        return definition
    props = {}
    for field, prop in fn["parameters"].get("properties", {}).items():
        prop = dict(prop)
        if field in FIELDS.get(name, {}):
            text = FIELDS[name][field]
            if text is None:
                prop.pop("description", None)
            else:
                prop["description"] = text
        props[field] = prop
    params = {**fn["parameters"], "properties": props}
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": SUMMARIES.get(name, fn["description"]),
            "parameters": params,
        },
    }
