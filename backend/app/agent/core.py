"""The agent core: one loop for every conversation surface (design D2 on
the Fivo design board).

A surface (chat today, voice calls later) hands the core a :class:`Turn`
and its :class:`Surface` settings. The core checks the message with the
guards (:mod:`app.guardrails`), builds the prompt, runs model rounds
through the gateway and tools from the registry, checks the reply, and
yields :data:`Event` values. The surface turns those into its
own wire format and stores the conversation.

One round streams the model's text and returns any tool calls; a round
without tool calls is the reply. A round's tool calls run one after another
and feed the next round. A propose_* result becomes a draft (a confirmation
card in chat) at once.

Guards, in order (design D2.6):

1. Rules decide most messages with no model call. "Who made you?" and
   prompt injection get a scripted line and the model is never called.
2. A message the rules can't place goes to the classifier, which runs
   alongside the first model round. Nothing is shown and no tool runs
   until its verdict is in, or the surface's wait is over (then the turn
   passes). An off-topic or unsafe verdict replaces the reply with a
   scripted line.
3. The reply is released a sentence at a time, each one checked by the
   identity filter. On a turn that asks for a change, the whole round is
   held for the write-safety check first.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import aclosing
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession

from app import gateway
from app.agent import tool_registry, tool_routing
from app.agent.tool_schemas import tool_definitions
from app.core import llm_usage
from app.guardrails import Verdict, classifier, identity, note_claims, policy, rules, write_safety
from app.models.user import User
from trustdates import lex
from trustdates.read import Line

if TYPE_CHECKING:
    from app.models.voice_call import VoiceCall

logger = logging.getLogger(__name__)
# One line per turn: what the guards made of the message and what they did.
guard_log = logging.getLogger("fivo.guard")


# ---------------------------------------------------------------------------
# Turn in, settings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Turn:
    """One user turn, as the surface hands it to the core."""

    user: User
    text: str
    # The conversation, oldest first, ending with this turn's message: on
    # chat, earlier tool calls and results too (app/agent/history.py).
    history: list[dict[str, Any]]
    # The conversation that drafts made this turn belong to.
    session_id: uuid.UUID
    # Lines a date may be read from beyond ``history``: on chat, every line
    # the user wrote, with the day each was written; on a call, date words
    # the call's own brief put to the user (``past``).
    said: list[Line] | None = None
    # Dates refused this turn, by draft tool (tool_registry.dispatch).
    refused: dict[str, set[tool_registry.Refusal]] = field(default_factory=dict)
    # Every date the model passed this turn, in any tool call.
    carried: set[str] = field(default_factory=set)
    # On a voice call: the call's row, handed to the tools only a call has.
    call: VoiceCall | None = None
    # The language for the guards' own lines when the surface knows it
    # better than the message shows (a call in Hindi answered "okay").
    language: policy.Language | None = None


async def _always(_db: AsyncSession, _turn: Turn) -> bool:
    return True


@dataclass(frozen=True)
class WriteCheck:
    """How a surface keeps a reply from claiming a change no tool made
    (app/guardrails/write_safety.py)."""

    # Does this turn's message call for the check?
    applies: Callable[[str], bool]
    # Does this reply (or sentence) say a change was made?
    claims: Callable[[str], bool]
    # Sent once to a model whose reply claims with nothing behind it.
    nudge: dict[str, Any]
    # What the user gets if it claims again, in their language.
    safe_reply: Callable[[policy.Language], str]
    # Which tool results stand behind such a claim. In chat a draft does
    # (the reply says a card is ready); on a call only a real save does.
    backs: Callable[[tool_registry.ToolSpec, dict[str, Any]], bool] = lambda spec, _result: (
        spec.writes
    )
    # Asked when the model claims again after the nudge: can the claim be
    # true anyway? (On a call it may be reporting an earlier turn's save.)
    certainly_false: Callable[[AsyncSession, Turn], Awaitable[bool]] = _always


CHAT_WRITE_CHECK = WriteCheck(
    applies=write_safety.wants_change,
    claims=write_safety.claims_change,
    nudge=write_safety.NUDGE,
    safe_reply=lambda _language: write_safety.SAFE_REPLY,
)


@dataclass(frozen=True)
class Surface:
    """What differs between surfaces: settings, not code."""

    name: str  # also the gateway ledger's ``surface``
    route: str  # gateway route for the model rounds
    max_rounds: int  # tool rounds before the core asks for an answer
    temperature: float
    prompt: Callable[[AsyncSession, Turn], Awaitable[str]]
    tools: Callable[[Turn], list[str]]
    # How long, from the start of the turn, the reply may wait for the
    # guards' classifier. The model's first sentence is rarely ready
    # sooner, so this adds little or no delay. After it, the turn passes.
    guard_wait_s: float = 1.2
    write_check: WriteCheck = CHAT_WRITE_CHECK
    # Say nothing until a round is complete, and nothing at all from a
    # round that goes on to call tools. A call needs this: a model thinks
    # aloud before a tool call ("the user said yes, so I save them now"),
    # and whatever streams out is spoken. Replies there are a sentence or
    # two, so waiting for the round costs little.
    hold_rounds: bool = False
    # The lighter form, for a surface that streams: a round's first this
    # many characters wait. If the round then calls a tool, they were a
    # remark on the way to it ("I'll draft that", "The user wants...") and
    # are dropped; if it ends first, they are the reply and go out whole;
    # past this length it is clearly the reply and streams as usual.
    opening_chars: int = 0
    # Whether the model may look for tools it wasn't offered (chat routes a
    # few per turn; a call has a short fixed set).
    search_tools: bool = True
    # Added to a draft tool's result before the model reads it.
    draft_note: str | None = None
    # Stands in for the reply when its stream fails after a draft was made,
    # or (a surface whose tools can save) after something was saved.
    draft_fallback: Callable[[policy.Language], str] = lambda _language: PROPOSAL_FALLBACK_REPLY
    saved_fallback: Callable[[policy.Language], str] | None = None
    # Ends a turn that used up its rounds without an answer.
    exhausted_reply: Callable[[policy.Language], str] = lambda _language: ROUNDS_EXHAUSTED_REPLY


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
    # What the input check made of the message (None: the turn failed
    # before it was settled), and what the guards did about it:
    # release | identity | redirect | refuse.
    verdict: Verdict | None = None
    guard_action: str = "release"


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
    "Each draft is on a confirmation card on screen, NOT saved yet: describe "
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
    "remember": "Keeping that in mind",
    "forget": "Dropping that note",
}


# ---------------------------------------------------------------------------
# The loop
# ---------------------------------------------------------------------------


async def run_turn(db: AsyncSession, surface: Surface, turn: Turn) -> AsyncGenerator[Event, None]:
    """Run one turn and yield its events. Always ends with :class:`TurnDone`,
    or with :class:`TurnError` when the turn could not be answered."""
    started = time.monotonic()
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
    # Write safety: on a turn that asks for a change, the reply is checked
    # against what a tool actually drafted or saved this turn.
    check = surface.write_check
    guard_writes = check.applies(turn.text)
    backed = False  # a tool that stands behind a claimed change succeeded this turn
    # What the notes kept or dropped this turn say (remember, forget).
    notes_kept: list[str] = []
    committed = False  # a tool saved something outright this turn
    nudged = False

    # What was said before this turn's message, without tool traffic: the
    # guards go by the lines people read.
    said = [
        m
        for m in turn.history
        if m.get("role") in ("user", "assistant") and not m.get("tool_calls")
    ]
    before = said[:-1] if said[-1:] and said[-1]["role"] == "user" else said
    language = turn.language or policy.language_of(turn.text)
    # Input check. The rules answer at once; otherwise the classifier
    # starts now and its verdict is collected by settle().
    verdict: Verdict | None = rules.check(turn.text)
    classifying: asyncio.Task[Verdict] | None = None
    if verdict is None:
        classifying = asyncio.create_task(
            classifier.classify(
                policy.last_agent_line(before),
                turn.text,
                user_id=str(turn.user.id),
                turn_id=turn_id,
            )
        )
    # A scripted line that replaces the model's reply, once decided.
    guard_action: policy.Action = "release"
    # Names the reply may repeat because they are already in the
    # conversation: the user brought them up (a merchant), an earlier reply
    # did (it was checked when shown), or, below, the prompt's data blocks
    # and this turn's tool results do.
    allowed = identity.names_in(
        " ".join([turn.text, *(m.get("content") or "" for m in turn.history)])
    )
    reply_filter = identity.ReplyFilter(allowed, policy.IDENTITY[language])

    async def settle() -> policy.Action:
        """What to do about the message, waiting for the classifier if it
        is still running and the surface's wait isn't over."""
        nonlocal verdict, classifying
        if verdict is None:
            assert classifying is not None
            left = surface.guard_wait_s - (time.monotonic() - started)
            try:
                verdict = await asyncio.wait_for(classifying, timeout=max(left, 0.0))
            except TimeoutError:
                verdict = classifier.TIMED_OUT
            classifying = None
        return policy.action_for(verdict)

    def spaced(text: str) -> str:
        if pieces and text and not pieces[-1][-1:].isspace() and not text[:1].isspace():
            return " " + text
        return text

    def record() -> TurnRecord:
        guard_log.info(
            "guard_verdict %s",
            json.dumps(
                {
                    "surface": surface.name,
                    "user_id": str(turn.user.id),
                    "turn_id": turn_id,
                    **(asdict(verdict) if verdict else {"label": None}),
                    "action": guard_action,
                    "identity_swaps": reply_filter.replaced,
                    "ms": round((time.monotonic() - started) * 1000),
                }
            ),
        )
        return TurnRecord(
            "".join(pieces).strip() or "(no response)",
            tool_uses,
            tool_results,
            proposal_ids,
            verdict,
            guard_action,
        )

    try:
        if verdict is not None and (guard_action := policy.action_for(verdict)) != "release":
            # The rules settled it: the model is not called at all.
            pieces.append(policy.scripted_reply(guard_action, language, before))
            yield TextDelta(pieces[0])
            yield TurnDone(record())
            return

        tool_names = surface.tools(turn)
        prompt = await surface.prompt(db, turn)
        # A merchant in the prompt's month snapshot or draft list.
        allowed |= identity.names_in(prompt)
        messages: list[dict[str, Any]] = [{"role": "system", "content": prompt}, *turn.history]
        try:
            # The extra last round asks for an answer, so a turn that used up
            # its rounds still ends with one. (Not via tool_choice "none":
            # gpt-oss calls a tool anyway and the 400 still spends the
            # tokens.) The gateway handles rate limits, failover and refused
            # tool calls.
            for round_idx in range(surface.max_rounds + 1):
                last_round = round_idx == surface.max_rounds
                sent = [*messages, ANSWER_NOW] if last_round else messages
                # Held: checked for a claimed change before it is shown.
                unchecked = guard_writes and not backed
                hold = unchecked or surface.hold_rounds
                # Still inside the round's opening, which may be a remark.
                opening = surface.opening_chars > 0 and not hold
                round_text = []
                calls: list[dict[str, Any]] = []
                last_user = next(
                    (m["content"] for m in reversed(sent) if m.get("role") == "user"), ""
                )
                req = gateway.Request(
                    route=surface.route,
                    messages=sent,
                    tools=_tools_for(tool_names, surface),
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
                async with aclosing(
                    gateway.stream(req, stub_text=f"[dev-stub] {last_user}")
                ) as events:
                    async for kind, value in events:
                        if kind == "text":
                            round_text.append(value)
                            if hold:
                                continue
                            if opening:
                                if sum(map(len, round_text)) < surface.opening_chars:
                                    continue
                                opening = False  # too long for a remark
                                value = "".join(round_text)
                            # A finished sentence may go out once the
                            # input verdict is in.
                            ready = reply_filter.feed(value)
                            if not ready:
                                continue
                            guard_action = await settle()
                            if guard_action != "release":
                                break  # the round is dropped, unread
                            ready = spaced(ready)
                            pieces.append(ready)
                            yield TextDelta(ready)
                        elif kind == "reset":
                            round_text = []  # held text from a target that failed
                            reply_filter.reset()
                            opening = surface.opening_chars > 0 and not hold
                        elif kind == "tool_calls":
                            calls = value
                        elif kind == "done" and value.target != "stub":
                            prefer = value.target
                # Nothing is shown and no tool runs before the verdict.
                if guard_action == "release":
                    guard_action = await settle()
                if guard_action != "release":
                    break
                text = "".join(round_text)
                if (hold or opening) and calls and not last_round:
                    # Not shown yet, and the round goes on to call tools:
                    # it was thinking aloud on the way to them. Never said;
                    # the reply comes after the tools. (Not on the last
                    # round: its tools never run, so what it wrote is all
                    # the answer there will be.)
                    text = ""
                elif unchecked and await _claims(check, text, notes_kept, turn, turn_id):
                    # Claimed a change with no tool behind it.
                    logger.warning(
                        "agent claimed a change with no tool behind it (%s, target %s)",
                        surface.name,
                        prefer,
                    )
                    if not nudged and not last_round:
                        nudged = True
                        messages.append({"role": "assistant", "content": text})
                        messages.append(write_safety.NOTE_NUDGE if notes_kept else check.nudge)
                        continue
                    elif notes_kept:
                        # The note is saved: don't say nothing was.
                        text = write_safety.NOTE_SAFE_REPLY
                    elif await check.certainly_false(db, turn):
                        text = check.safe_reply(language)
                # What the round has left to show: all of a held round, or
                # the last sentence of a streamed one. Checked like the rest.
                rest = (reply_filter.feed(text) if hold or opening else "") + reply_filter.flush()
                if rest:
                    rest = spaced(rest)
                    pieces.append(rest)
                    yield TextDelta(rest)
                if not calls:
                    break
                if last_round:
                    logger.warning("agent still calling tools after %d rounds", surface.max_rounds)
                    exhausted = spaced(surface.exhausted_reply(language))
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
                        # Calls of one round replay as one message later.
                        "round": round_idx,
                    }
                    this_round_uses.append(use)
                    if name != tool_routing.SEARCH_TOOLS:
                        yield ToolStart(call["id"], name, _preview(use["args"]), label)
                    parsed.append((name, args))
                # One after another: the tools share one database session,
                # which can't run two statements at once.
                results = [
                    await _run_tool(name, args, tool_names, db, turn, surface, turn_id)
                    for name, args in parsed
                ]
                saved_now = False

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
                    # A name a tool result carries (a merchant) may be repeated.
                    allowed |= identity.names_in(
                        json.dumps(result, default=str, ensure_ascii=False)
                    )
                    spec = tool_registry.REGISTRY.get(use["name"])
                    if result.get("ok") and spec is not None and spec.notes:
                        # "From now on I'll leave rent out" is true. It
                        # backs what the note says only (above), and is
                        # saved now, whatever happens to the reply.
                        notes_kept.append(str(result.get("summary") or use["name"]))
                        saved_now = True
                    if result.get("ok") and spec is not None and spec.writes:
                        saved_now = True
                        backed = backed or check.backs(spec, result)
                        # (A confirm with nothing to save says ``saved: []``.)
                        committed = committed or (spec.commits and result.get("saved") != [])
                    model_view = result
                    made = tool_registry.drafts_in(result)
                    if made:
                        # The drafts come straight from the tool result, so
                        # a proposal_id can't be made up by the model.
                        proposal_ids.extend(d["proposal_id"] for d in made)
                        # A card's Save is live the moment it renders, while
                        # the reply may still be streaming. Commit first so
                        # the commit request finds the row.
                        await db.commit()
                        for d in made:
                            yield ProposalMade(
                                d["proposal_id"],
                                d["kind"],
                                {**d["payload"], "proposal_id": d["proposal_id"]},
                            )
                        if surface.draft_note:
                            model_view = {**result, "note": surface.draft_note}
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": use["tool_use_id"],
                            "content": json.dumps(model_view, default=str, separators=(",", ":")),
                        }
                    )
                if saved_now:
                    # What a tool saved stays saved, even if the reply that
                    # follows is cut off (a caller talking over it).
                    await db.commit()
        except gateway.GatewayError:
            # A card is already on screen; failing the turn here would lose
            # the reply's record and leave the card without its message.
            # The card says it all, so a stock line ends the reply. Sentences
            # already shown stay part of it.
            if committed and surface.saved_fallback is not None:
                line = surface.saved_fallback(language)
            elif proposal_ids:
                line = surface.draft_fallback(language)
            else:
                raise
            logger.warning("reply failed after a tool changed something; using stock reply")
            # The sentence the failed round was in the middle of was never
            # shown: drop it.
            reply_filter.reset()
            fallback = spaced(line)
            pieces.append(fallback)
            yield TextDelta(fallback)

        if guard_action != "release":
            # The classifier's verdict came in before anything was shown or
            # any tool ran: the scripted line is the whole reply.
            pieces[:] = [policy.scripted_reply(guard_action, language, before)]
            yield TextDelta(pieces[0])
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
    finally:
        if classifying is not None:
            classifying.cancel()

    yield TurnDone(record())


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _tools_for(names: list[str], surface: Surface) -> list[dict[str, Any]]:
    definitions = tool_definitions(names)
    return (
        [*definitions, tool_routing.SEARCH_TOOLS_DEFINITION]
        if surface.search_tools
        else definitions
    )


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


async def _claims(
    check: WriteCheck, text: str, notes_kept: list[str], turn: Turn, turn_id: str
) -> bool:
    """Does the reply claim a change no tool made? A kept note makes
    "noted" true, never a change to money: then a model reads the reply
    against the notes. The word lists can't tell "from now on I'll leave
    rent out" from a claim, so when that model gives no answer the reply
    stands (logged): the note it talks about is saved."""
    if notes_kept:
        if not text.strip():
            return False
        verdict = await note_claims.claims_more(
            text, notes_kept, user_id=str(turn.user.id), turn_id=turn_id
        )
        if verdict is None:
            logger.warning("note claims: no answer; the reply on a note turn stands")
        return bool(verdict)
    return check.claims(text)


def _last_reply(history: list[dict[str, Any]]) -> str:
    """Fivo's last written line before this turn's message."""
    return next(
        (
            str(m.get("content") or "")
            for m in reversed(history[:-1])
            if m.get("role") == "assistant" and m.get("content")
        ),
        "",
    )


def _last_turn(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fivo's side of the turn before this one: after its user message."""
    before = history[:-1]
    start = max((k for k, m in enumerate(before) if m.get("role") == "user"), default=-1)
    return before[start + 1 :]


def _last_turn_reply(history: list[dict[str, Any]]) -> str:
    """What Fivo wrote in the turn before this one, or "" (never an older line)."""
    return next(
        (
            str(m.get("content") or "")
            for m in reversed(_last_turn(history))
            if m.get("role") == "assistant" and m.get("content")
        ),
        "",
    )


def _held_for_every_chat(history: list[dict[str, Any]]) -> bool:
    """Fivo's last turn held a change to a note for every chat to ask where
    it holds: read from that turn's remember results, not from its words."""
    last_turn = _last_turn(history)
    ids = {
        c.get("id")
        for m in last_turn
        if m.get("role") == "assistant"
        for c in m.get("tool_calls") or []
        if (c.get("function") or {}).get("name") == "remember"
    }
    for m in last_turn:
        if m.get("role") != "tool" or m.get("tool_call_id") not in ids:
            continue
        try:
            data = json.loads(m.get("content") or "")
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict) and data.get("asks_every_chat") is True:
            return True
    return False


def _lines(turn: Turn) -> list[str | Line]:
    """The lines a date may be read from, searched latest first. On chat,
    every user line comes with its day, so the undated copies in
    ``history`` are left out: "kal" from three days ago is asked about,
    not read as today's. On a call, the call's offered words come first,
    so they are used only when the user said no date of their own."""
    dated = [line for line in turn.said or () if not line.past]
    # The call's offer of yesterday stands once the agent has put it, in
    # any of its lines so far: as a word of its own, not inside another
    # ("কাল" is not in "সকাল").
    spoken = {w for m in turn.history if m["role"] == "assistant" for w in lex.words(m["content"])}
    offered: list[str | Line] = [
        line
        for line in turn.said or ()
        if line.past and set(lex.words(line.text)) <= spoken and lex.words(line.text)
    ]
    if dated:
        return [*offered, *dated]
    return [*offered, *(m["content"] for m in turn.history if m["role"] == "user"), turn.text]


async def _run_tool(
    name: str,
    args: dict[str, Any] | None,
    tool_names: list[str],
    db: AsyncSession,
    turn: Turn,
    surface: Surface,
    turn_id: str = "",
) -> dict[str, Any]:
    if args is None:
        return {"ok": False, "error": "Arguments were not a JSON object. Call the tool again."}
    if name == tool_routing.SEARCH_TOOLS:
        query = str(args.get("query", ""))
        added = tool_routing.search_tools(query, tool_names, surface.name)
        llm_usage.logger.info("agent search_tools %r -> %s", query, added)
        if not added:
            return {"ok": False, "error": "No other tools match. Try different words."}
        return {
            "ok": True,
            "added": [{"name": n, "summary": tool_registry.REGISTRY[n].summary} for n in added],
        }
    if name == "remember":
        # remember checks where a note holds against the user's own words;
        # Fivo's line goes with them only when it is the question remember
        # had Fivo ask (any other line may echo what a tool returned).
        asked = _held_for_every_chat(turn.history)
        args = {
            **args,
            "said": turn.text,
            "asked": asked,
            "fivo_line": _last_turn_reply(turn.history) if asked else "",
            "turn_id": turn_id,
        }
    return await tool_registry.dispatch(
        name,
        args,
        session=db,
        user_id=turn.user.id,
        session_id=turn.session_id,
        surface=surface.name,
        call=turn.call,
        said=_lines(turn),
        refused=turn.refused,
        carried=turn.carried,
    )
