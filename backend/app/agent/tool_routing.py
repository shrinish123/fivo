"""Which tools to offer the model on a turn.

Every tool definition is re-sent on every model call (all 23 cost about
2,700 tokens a call on gpt-oss, and Groq's prompt cache doesn't hold them),
so tools are deferred the way Anthropic's tool search tool defers them:

1. ``ALWAYS``: the two most-used tools, offered on every call.
2. Keyword routing: the groups whose keywords appear in this message or
   the user's previous one (so a follow-up like "make it 270" keeps the
   tools of the turn before). A local search with no extra model round.
3. ``search_tools``: when the model needs a tool it wasn't given, it
   searches by a few words; the best matches are added for the next round.

Keyword matching is deliberately loose: offering a group that isn't needed
costs a few hundred tokens, while missing one costs a search round.
"""

from __future__ import annotations

import re
from typing import Any

from app.agent.tool_registry import CHAT, REGISTRY

ALWAYS: tuple[str, ...] = ("list_transactions", "category_breakdown")

GROUPS: dict[str, tuple[tuple[str, ...], str]] = {
    "reads": (
        (
            "get_transaction",
            "monthly_summary",
            "spending_trend",
            "search_merchants",
            "list_categories",
        ),
        r"trend|month|year|week|compar|vs\b|merchant|shop|store|where|categor|"
        r"income|earn|saving|net\b|detail|which|biggest|most|average|usual",
    ),
    "transaction_edits": (
        (
            "propose_create_transaction",
            "propose_update_transaction",
            "propose_delete_transaction",
        ),
        r"\d|\b(log|add|record|note|spent|paid|pay|bought|buy|got|received|earned|"
        r"salary|refund|change|edit|update|fix|correct|rename|delete|remove|undo|"
        r"wrong|kharch\w*|diya|liya|bhara)\b",
    ),
    "budget": (
        ("list_budgets", "budget_contributions", "propose_set_budget"),
        r"budget|limit|overspen|over spen|\bcap\b|on track",
    ),
    "recurring": (
        (
            "list_recurring",
            "propose_create_recurring",
            "propose_update_recurring",
            "propose_pause_recurring",
            "propose_cancel_recurring",
        ),
        r"recurr|subscri|repeat|regular|every|monthly|weekly|yearly|automat|"
        r"auto.?pay|auto.?debit|mandate|standing|fixed|bills?\b|\brent\b|\bemi\b|"
        r"\bsip\b|netflix|spotify|prime|pause|resume|cancel",
    ),
    "distribute": (
        ("propose_distribute_transaction", "propose_clear_distribution"),
        r"spread|distribut|amorti|over \d+ months|across \d+ months|split .*months",
    ),
    "filing": (
        ("set_merchant_category", "list_categories"),
        r"from now on|always|every time|categor|\bunder\b|\bfile[ds]?\b|\btreat\b|"
        r"\bcounts? as\b|\bshould (be|go)\b|\bbelongs?\b|hamesha",
    ),
    "export": (("prepare_export",), r"export|csv|pdf|download|statement|report"),
    "accounts": (("list_accounts",), r"account|balance|bank|wallet|\bcards?\b"),
    "insights": (("list_insights",), r"insight|tip|advice|suggest|save more|how am i doing"),
}

SEARCH_TOOLS = "search_tools"

SEARCH_TOOLS_DEFINITION: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": SEARCH_TOOLS,
        "description": (
            "Find a tool you need that isn't listed, by a few words (e.g. "
            "'spending trend by month', 'pause subscription', 'export csv'). "
            "The best matches are added for your next step."
        ),
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
}

_STOP = {"a", "an", "the", "my", "of", "to", "for", "by", "and", "or", "in", "on", "tool"}


def select_tools(user_text: str, previous_user_text: str = "") -> list[str]:
    text = f"{user_text}\n{previous_user_text}".lower()
    names = list(ALWAYS)
    for tools, pattern in GROUPS.values():
        if re.search(pattern, text):
            names.extend(t for t in tools if t not in names)
    return names


def _words(text: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z]+", text.lower())} - _STOP


def search_tools(query: str, offered: list[str], surface: str = CHAT, limit: int = 3) -> list[str]:
    """Add the best ``limit`` matches for ``query`` among the surface's
    tools not yet offered; returns the names added. A word in a tool's
    name counts three times a word in its description."""
    words = _words(query)
    scored = []
    for name, spec in REGISTRY.items():
        if name in offered or surface not in spec.surfaces:
            continue
        score = 3 * len(words & _words(name.replace("_", " "))) + len(words & _words(spec.summary))
        if score:
            scored.append((score, name))
    added = [name for _, name in sorted(scored, key=lambda x: (-x[0], x[1]))[:limit]]
    offered.extend(added)
    return added
