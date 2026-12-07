"""The agent core: one loop for every conversation surface (design D2 on
the Fivo design board).

A surface (chat today, voice calls later) hands the core a :class:`Turn`
and its :class:`Surface` settings. The core builds the prompt, runs model
rounds through the gateway and tools from the registry, applies write
safety, and yields :data:`Event` values. The surface turns those into its
own wire format and stores the conversation.

One round streams the model's text and returns any tool calls; a round
without tool calls is the reply. A round's tool calls run one after another
and feed the next round. A propose_* result becomes a draft (a confirmation
card in chat) at once.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app import gateway
from app.agent import tool_registry, tool_routing, write_guard
from app.agent.tool_schemas import tool_definitions
from app.core import llm_usage
from app.models.user import User

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Turn in, settings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Turn:
    """One user turn, as the surface hands it to the core."""

    user: User
    text: str
    # Earlier user and assistant lines and this turn's, oldest first.
    history: list[dict[str, str]]
    # The conversation that drafts made this turn belong to.
    session_id: uuid.UUID


@dataclass(frozen=True)
class Surface:
    """What differs between surfaces: settings, not code."""

    name: str  # also the gateway ledger's ``surface``
    route: str  # gateway route for the model rounds
    max_rounds: int  # tool rounds before the core asks for an answer
    temperature: float
    prompt: Callable[[AsyncSession, Turn], Awaitable[str]]
    tools: Callable[[Turn], list[str]]


# ---------------------------------------------------------------------------
# Events out
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TextDelta:
    delta: str


@dataclass(frozen=True)
class ToolStart:
    tool_id: str
    name: str
    args_preview: dict[str, Any]
    step_summary: str


@dataclass(frozen=True)
class ToolResult:
    tool_id: str
    summary: str
    ok: bool
    data: dict[str, Any]


@dataclass(frozen=True)
class ProposalMade:
    proposal_id: str
    kind: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class TurnError:
    code: str
    message: str
    retriable: bool


@dataclass(frozen=True)
class TurnRecord:
    text: str
    tool_uses: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    proposal_ids: list[str]  # every draft made this turn, in order


@dataclass(frozen=True)
class TurnDone:
    record: TurnRecord


Event = TextDelta | ToolStart | ToolResult | ProposalMade | TurnError | TurnDone


# ---------------------------------------------------------------------------
# Fixed lines
# ---------------------------------------------------------------------------

# Stands in for the reply when its stream fails after a card was proposed.
PROPOSAL_FALLBACK_REPLY = "Here's the draft. Check it and save when it looks right."

# Sent (not stored) before the last allowed round.
ANSWER_NOW = {
    "role": "user",
    "content": "(Answer now from the results above. Don't call more tools.)",
}
ROUNDS_EXHAUSTED_REPLY = (
    "I looked through a lot and couldn't pin that down. Could you ask it more specifically?"
)

# Added to a propose_* result before the model reads it.
DRAFT_NOTE = (
    "This is a draft on a confirmation card on screen, NOT saved yet: describe "
    "it as a draft to review and save, not as done."
)

_STEP_LABELS = {
    "list_transactions": "Looking up transactions",
    "get_transaction": "Opening the transaction",
    "monthly_summary": "Totting up the month",
    "category_breakdown": "Breaking down by category",
    "spending_trend": "Checking the trend",
    "search_merchants": "Finding the merchant",
    "list_categories": "Checking categories",
    "list_budgets": "Checking budgets",
    "budget_contributions": "Checking what's in the budget",
    "list_recurring": "Checking recurring payments",
    "list_accounts": "Checking accounts",
    "list_insights": "Reading insights",
    "prepare_export": "Preparing the export",
}


# ---------------------------------------------------------------------------
# The loop
# ---------------------------------------------------------------------------


async def run_turn(db: AsyncSession, surface: Surface, turn: Turn) -> AsyncGenerator[Event, None]:
    """Run one turn and yield its events. Always ends with :class:`TurnDone`,
    or with :class:`TurnError` when the turn could not be answered."""
    tool_uses: list[dict[str, Any]] = []
    tool_results: list[dict[str, Any]] = []
    proposal_ids: list[str] = []
    # The reply as shown, piece by piece; a piece after an earlier one
    # starts with a space when the earlier one doesn't end in one.
    pieces: list[str] = []
    round_text: list[str] = []
    # The target that answered first is tried first for the rest of the
    # turn, so one turn tends to stay on one model.
    turn_id = uuid.uuid4().hex
    prefer: str | None = None
    # Write safety: on a turn that asks for a change, hold the reply back
    # until it's checked against what was actually drafted.
    guard_writes = write_guard.wants_change(turn.text)
    nudged = False

    def spaced(text: str) -> str:
        if pieces and text and not pieces[-1][-1:].isspace() and not text[:1].isspace():
            return " " + text
        return text

    try:
        tool_names = surface.tools(turn)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": await surface.prompt(db, turn)},
            *turn.history,
        ]
        try:
            # The extra last round asks for an answer, so a turn that used up
            # its rounds still ends with one. (Not via tool_choice "none":
            # gpt-oss calls a tool anyway and the 400 still spends the
            # tokens.) The gateway handles rate limits, failover and refused
            # tool calls.
            for round_idx in range(surface.max_rounds + 1):
                last_round = round_idx == surface.max_rounds
                sent = [*messages, ANSWER_NOW] if last_round else messages
                hold = guard_writes and not proposal_ids
                round_text = []
                calls: list[dict[str, Any]] = []
                last_user = next(
                    (m["content"] for m in reversed(sent) if m.get("role") == "user"), ""
                )
                req = gateway.Request(
                    route=surface.route,
                    messages=sent,
                    tools=_tools_for(tool_names),
                    stream=True,
                    temperature=surface.temperature,
                    user_id=str(turn.user.id),
                    surface=surface.name,
                    turn_id=turn_id,
                    prefer=prefer,
                    # Held text isn't out yet, so a failure mid-reply may
                    # still move to another target.
                    failover_after_text=hold,
                )
                async for kind, value in gateway.stream(req, stub_text=f"[dev-stub] {last_user}"):
                    if kind == "text":
                        if not hold:
                            if not round_text:
                                value = spaced(value)
                            yield TextDelta(value)
                        round_text.append(value)
                    elif kind == "reset":
                        round_text = []  # held text from a target that failed
                    elif kind == "tool_calls":
                        calls = value
                    elif kind == "done" and value.target != "stub":
                        prefer = value.target
                text = "".join(round_text)
                drafts = any(_tool_name(c["name"]).startswith("propose_") for c in calls)
                if hold and not drafts and write_guard.claims_change(text):
                    # Claimed a change with no draft behind it.
                    logger.warning("agent claimed a change with no draft (target %s)", prefer)
                    if calls:
                        text = ""  # tools run next; the reply comes after them
                    elif not nudged and not last_round:
                        nudged = True
                        messages.append({"role": "assistant", "content": text})
                        messages.append(write_guard.NUDGE)
                        continue
                    else:
                        text = write_guard.SAFE_REPLY
                if hold and text:
                    text = spaced(text)
                    yield TextDelta(text)
                if text:
                    pieces.append(text)
                if not calls:
                    break
                if last_round:
                    logger.warning("agent still calling tools after %d rounds", surface.max_rounds)
                    exhausted = spaced(ROUNDS_EXHAUSTED_REPLY)
                    pieces.append(exhausted)
                    yield TextDelta(exhausted)
                    break

                for i, call in enumerate(calls):
                    call["id"] = call["id"] or f"call_{round_idx}_{i}"
                messages.append(
                    {
                        "role": "assistant",
                        "content": "".join(round_text).strip(),
                        "tool_calls": [
                            {
                                "id": c["id"],
                                "type": "function",
                                "function": {
                                    "name": c["name"],
                                    "arguments": c["arguments"] or "{}",
                                },
                                # Gemini's thought signature, sent back as received.
                                **(
                                    {"extra_content": c["extra_content"]}
                                    if c.get("extra_content")
                                    else {}
                                ),
                            }
                            for c in calls
                        ],
                    }
                )

                this_round_uses: list[dict[str, Any]] = []
                parsed: list[tuple[str, dict[str, Any] | None]] = []
                for call in calls:
                    name = _tool_name(call["name"])
                    args = _parse_args(call["arguments"])
                    label = _step_label(name)
                    use: dict[str, Any] = {
                        "tool_use_id": call["id"],
                        "name": name,
                        "args": args if args is not None else {},
                        "step_summary": label,
                    }
                    this_round_uses.append(use)
                    if name != tool_routing.SEARCH_TOOLS:
                        yield ToolStart(call["id"], name, _preview(use["args"]), label)
                    parsed.append((name, args))
                # One after another: the tools share one database session,
                # which can't run two statements at once.
                results = [
                    await _run_tool(name, args, tool_names, db, turn) for name, args in parsed
                ]

                for use, result in zip(this_round_uses, results, strict=True):
                    if use["name"] != tool_routing.SEARCH_TOOLS:
                        tool_uses.append(use)
                        tool_results.append(
                            {
                                "tool_use_id": use["tool_use_id"],
                                "result": result,
                                "ok": bool(result.get("ok")),
                            }
                        )
                        yield ToolResult(
                            tool_id=use["tool_use_id"],
                            summary=result.get("summary") or result.get("error") or "Done",
                            ok=bool(result.get("ok")),
                            data={k: v for k, v in result.items() if k not in {"ok", "summary"}},
                        )
                    model_view = result
                    if result.get("ok") and result.get("proposal_id"):
                        # The draft comes straight from the tool result, so
                        # its proposal_id can't be made up by the model.
                        proposal_ids.append(result["proposal_id"])
                        # A card's Save is live the moment it renders, while
                        # the reply may still be streaming. Commit first so
                        # the commit request finds the row.
                        await db.commit()
                        yield ProposalMade(
                            result["proposal_id"],
                            result["kind"],
                            {**result["payload"], "proposal_id": result["proposal_id"]},
                        )
                        model_view = {**result, "note": DRAFT_NOTE}
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": use["tool_use_id"],
                            "content": json.dumps(model_view, default=str, separators=(",", ":")),
                        }
                    )
        except gateway.GatewayError:
            # A card is already on screen; failing the turn here would lose
            # the reply's record and leave the card without its message.
            # The card says it all, so a stock line ends the reply. Text the
            # failed round already showed stays part of it.
            if not proposal_ids:
                raise
            logger.warning("reply failed after a proposal; using stock reply")
            if round_text:
                pieces.append("".join(round_text))
            fallback = spaced(PROPOSAL_FALLBACK_REPLY)
            pieces.append(fallback)
            yield TextDelta(fallback)

        final_text = "".join(pieces).strip() or "(no response)"
    except gateway.QuotaExhausted:
        # User-safe message only. Raw upstream body (org ids, billing
        # URLs, etc.) stays in server logs.
        logger.warning("agent turn hit the daily limit on every model", exc_info=True)
        yield TurnError(
            "model_quota_daily", "The agent is at its daily limit. Please try again later.", False
        )
        return
    except gateway.RateLimited:
        logger.warning("agent turn hit per-minute limits on every model")
        yield TurnError(
            "model_rate_limited",
            "The agent is busy right now. Please try again in a minute.",
            True,
        )
        return
    except gateway.GatewayError:
        logger.exception("agent turn model failure")
        yield TurnError(
            "agent_unavailable",
            "Something went wrong while the agent was thinking. Please try again.",
            True,
        )
        return
    except Exception:  # noqa: BLE001 — catch-all so we never leak raw stacks
        logger.exception("agent turn unexpected failure")
        yield TurnError("internal", "Something went wrong. Please try again.", True)
        return

    yield TurnDone(TurnRecord(final_text, tool_uses, tool_results, proposal_ids))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _tools_for(names: list[str]) -> list[dict[str, Any]]:
    return [*tool_definitions(names), tool_routing.SEARCH_TOOLS_DEFINITION]


def _tool_name(raw: str) -> str:
    """gpt-oss sometimes prefixes names: "functions.list_transactions",
    "tool:propose_create_transaction", "tool_list_transactions"."""
    return re.split(r"[.:]", raw)[-1].removeprefix("tool_")


def _parse_args(raw: str) -> dict[str, Any] | None:
    try:
        args = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return None
    return args if isinstance(args, dict) else None


def _step_label(name: str) -> str:
    if name.startswith("propose_"):
        return "Drafting the change"
    return _STEP_LABELS.get(name, f"Running {name.replace('_', ' ')}")


def _preview(args: dict[str, Any]) -> dict[str, Any]:
    """Strip large fields from args so the event preview stays small."""
    out: dict[str, Any] = {}
    for k, v in args.items():
        if isinstance(v, str) and len(v) > 80:
            out[k] = v[:77] + "..."
        else:
            out[k] = v
    return out


async def _run_tool(
    name: str,
    args: dict[str, Any] | None,
    tool_names: list[str],
    db: AsyncSession,
    turn: Turn,
) -> dict[str, Any]:
    if args is None:
        return {"ok": False, "error": "Arguments were not a JSON object. Call the tool again."}
    if name == tool_routing.SEARCH_TOOLS:
        query = str(args.get("query", ""))
        added = tool_routing.search_tools(query, tool_names)
        llm_usage.logger.info("agent search_tools %r -> %s", query, added)
        if not added:
            return {"ok": False, "error": "No other tools match. Try different words."}
        return {
            "ok": True,
            "added": [{"name": n, "summary": tool_registry.REGISTRY[n].summary} for n in added],
        }
    return await tool_registry.dispatch(
        name, args, session=db, user_id=turn.user.id, session_id=turn.session_id
    )
