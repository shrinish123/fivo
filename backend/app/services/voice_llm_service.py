"""A voice call's turns: the model endpoint Bolna calls (design D2.8).

Bolna keeps the audio: it turns the caller's speech into text, sends the
conversation so far to ``POST /voice-llm/v1/chat/completions`` as an
OpenAI-style request, and speaks whatever text streams back. This module
answers that request with the agent core on the voice_call surface.

What Bolna sends as its system prompt is only a pointer to the call
(``fivo_call_id=<id>`` and ``fivo_language=<code>``, bolna/sync_agent.py):
the real prompt, the tools and the model are Fivo's. Of the messages, only
what was said (user and assistant lines) is used.

Bolna also sends requests of its own that are not a caller's turn (it
says: end-of-call and voicemail checks). They carry no pointer, and are
answered by the model as they come.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import unicodedata
import uuid
import weakref
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app import gateway
from app.agent import call_briefs, core, languages, surfaces
from app.agent.tools.errors import ToolError
from app.core.database import async_session_factory
from app.guardrails import policy
from app.services import voice_call_service

# One line per turn of a call. The app doesn't configure logging, so INFO
# from an ordinary logger is dropped; this one writes its own (as the
# guard log does).
logger = logging.getLogger("fivo.voice")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)

MODEL_ID = "fivo-agent"


def server_model_id(host: str) -> str:
    """The id a deployed server's model is registered under at Bolna. A
    model's URL can't be changed there, so the name carries the host: a
    server at a new address registers a new name, and an old name is never
    left answering for it from the old address."""
    return f"{MODEL_ID}-{host.split('.')[0]}"[:60]


def dev_model_id(host: str) -> str:
    """The id a dev tunnel's model is registered under at Bolna, for the
    same reason: every tunnel has a new address."""
    return f"{MODEL_ID}-dev-{host.split('.')[0]}"[:60]


_CALL_ID = re.compile(r"fivo_call_id\s*=\s*([0-9a-fA-F-]{36})")
_HAS_POINTER = re.compile(r"fivo_call_id\s*=")
_LANGUAGE = re.compile(r"fivo_language\s*=\s*([a-z]{2})")

# Stands in for the call's first line when the conversation Bolna sends
# opens with Fivo's greeting: a model expects the user to speak first.
CALL_CONNECTED = "(The call connected.)"

# Spoken while a turn's first tool runs, as Bolna's own tool calls did:
# otherwise the caller hears nothing until the tool and a second model
# round are done.
_FILLERS: dict[str, dict[str, str]] = {
    "en": {
        "propose_create_transaction": "Got it.",
        "propose_set_budget": "Got it.",
        "confirm_proposals": "Saving.",
        "discard_proposals": "Okay.",
        "spending_summary": "Let me check.",
        "mark_due_paid": "Marking it paid.",
        "record_promise": "Noting that.",
        "set_weekly_goal": "Setting that.",
    },
    "hi": {
        "propose_create_transaction": "ठीक है।",
        "propose_set_budget": "ठीक है।",
        "confirm_proposals": "Save कर रहे हैं।",
        "discard_proposals": "ठीक है।",
        "spending_summary": "एक सेकंड।",
        "mark_due_paid": "एक सेकंड।",
        "record_promise": "ठीक है।",
        "set_weekly_goal": "ठीक है।",
    },
}

# Spoken when a turn can't be answered at all.
_SORRY = {
    "en": "Sorry, I missed that. Could you say it again?",
    "hi": "माफ़ कीजिए, वो समझ नहीं आया। एक बार फिर बोलिए?",
    "hinglish": "Sorry, woh samajh nahi aaya. Ek baar phir boliye?",
}
# ...and when saying it again wouldn't help (the daily model limit).
_CANT_GO_ON = {
    "en": "Sorry, I can't carry on right now. Please add it in the Fivo app. Bye for now!",
    "hi": "माफ़ कीजिए, अभी आगे बात नहीं हो पाएगी। इसे Fivo app में जोड़ लीजिए। फिर मिलते हैं!",
    "hinglish": "Sorry, abhi aage baat nahi ho paayegi. Ise Fivo app mein add kar lijiye. Bye!",
}
_NO_CALL = "Sorry, something went wrong on my side. Please try again from the Fivo app."

# One turn of a call at a time: Bolna sends the next request when the
# caller speaks again, and two turns running at once could draft the same
# expense twice.
_turn_locks: weakref.WeakValueDictionary[uuid.UUID, asyncio.Lock] = weakref.WeakValueDictionary()

# Prompts being worked out for calls' next turns.
_preparing: set[asyncio.Task[None]] = set()


def _prepare_later(call_id: uuid.UUID) -> None:
    task = asyncio.create_task(_prepare(call_id))
    _preparing.add(task)
    task.add_done_callback(_preparing.discard)


async def _prepare(call_id: uuid.UUID) -> None:
    try:
        async with async_session_factory() as db:
            call, user = await voice_call_service.resolve_call(db, str(call_id))
            await call_briefs.render(db, call, user)
    except Exception:  # noqa: BLE001 — the next turn works it out itself
        logger.warning("voice_llm: could not prepare the next prompt", exc_info=True)


async def settle() -> None:
    """Wait for prompts still being prepared (tests, shutdown)."""
    while _preparing:
        await asyncio.gather(*list(_preparing), return_exceptions=True)


# Text meant for the eye that a voice would read out.
_UNSPEAKABLE = re.compile(r"[*_#`]+|^\s*[-•]\s+", re.MULTILINE)


@dataclass(frozen=True)
class Asked:
    """One request from Bolna, reduced to what the core needs."""

    # The call the request's system prompt points at; None for a request
    # of Bolna's own, or a pointer that was never filled in.
    call_id: uuid.UUID | None
    has_pointer: bool
    language: str | None
    # What was said so far, oldest first, ending with the caller's line.
    history: list[dict[str, str]]
    text: str


def _text(content: Any) -> str:
    """A message's text: a string, or the text parts of a content list."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and part.get("type") in (None, "text")
        )
    return ""


def read(body: dict[str, Any]) -> Asked:
    messages = [m for m in body.get("messages") or [] if isinstance(m, dict)]
    system = "\n".join(_text(m.get("content")) for m in messages if m.get("role") == "system")
    found = _CALL_ID.search(system)
    call_id: uuid.UUID | None = None
    if found:
        try:
            call_id = uuid.UUID(found.group(1))
        except ValueError:
            call_id = None
    language = _LANGUAGE.search(system)

    history: list[dict[str, str]] = []
    for m in messages:
        role, text = m.get("role"), _text(m.get("content")).strip()
        if role not in ("user", "assistant") or not text:
            continue
        if history and history[-1]["role"] == role:
            history[-1]["content"] += " " + text  # a line that arrived in pieces
        else:
            history.append({"role": role, "content": text})
    if history and history[0]["role"] == "assistant":
        history.insert(0, {"role": "user", "content": CALL_CONNECTED})
    last_is_user = bool(history) and history[-1]["role"] == "user"
    return Asked(
        call_id=call_id,
        has_pointer=bool(_HAS_POINTER.search(system)),
        language=language.group(1) if language else None,
        history=history,
        text=history[-1]["content"] if last_is_user else "",
    )


def _guard_language(call_language: str, text: str) -> policy.Language:
    """The language for the guards' own lines on a call."""
    return "hi" if call_language == "hi" else policy.language_of(text)


def _without_echo(piece: str, filler: str) -> str:
    """``piece`` without a leading repeat of the filler just spoken ("Got
    it." then "Got it: auto two forty..." would say it twice)."""
    words = filler.rstrip(".।! ").casefold()
    start = piece.lstrip()
    if not start.casefold().startswith(words):
        return piece
    after = start[len(words) :]
    if after[:1].isalnum() or (after[:1] and unicodedata.category(after[0]).startswith("M")):
        return piece  # a longer word ("Savings ..."), not the filler
    rest = after.lstrip(" .:,!।—-")
    return rest[:1].upper() + rest[1:]


def speakable(text: str) -> str:
    return _UNSPEAKABLE.sub("", text)


async def reply(body: dict[str, Any]) -> AsyncGenerator[str, None]:
    """The text to speak for one request, piece by piece."""
    asked = read(body)
    # The request's shape, never its words: what Bolna sends differs
    # between a call, its text chat and its own checks.
    logger.info(
        "voice_request %s",
        json.dumps(
            {
                "call_id": str(asked.call_id) if asked.call_id else None,
                "pointer": asked.has_pointer,
                "language": asked.language,
                "fields": sorted(k for k in body if k != "messages"),
                "roles": "".join(
                    str(m.get("role", "?"))[:1] if isinstance(m, dict) else "?"
                    for m in body.get("messages") or []
                ),
                "stream": bool(body.get("stream")),
            }
        ),
    )
    if not asked.has_pointer:
        async with aclosing(_side_request(body)) as pieces:
            async for piece in pieces:
                yield piece
        return
    if asked.call_id is None:
        logger.warning("voice_llm: the call pointer was not filled in")
        yield _NO_CALL
        return
    if not asked.text:
        # Nothing new from the caller: nothing to answer.
        logger.info("voice_llm: request for call %s has no caller line", asked.call_id)
        return

    lock = _turn_locks.get(asked.call_id)
    if lock is None:
        lock = _turn_locks[asked.call_id] = asyncio.Lock()
    async with lock, async_session_factory() as db, aclosing(_turn(db, asked)) as pieces:
        async for piece in pieces:
            yield piece


async def _turn(db: AsyncSession, asked: Asked) -> AsyncGenerator[str, None]:
    assert asked.call_id is not None
    started = time.monotonic()
    try:
        call, user = await voice_call_service.resolve_call(db, str(asked.call_id))
    except ToolError as exc:
        logger.warning("voice_llm: %s", exc)
        yield _NO_CALL
        return
    if asked.language in languages.NAMES and asked.language != call.language:
        # Bolna switched languages mid-call: the caller started speaking
        # another one. The prompt follows.
        call.language = asked.language
        await db.commit()

    language = _guard_language(call.language, asked.text)
    turn = core.Turn(
        user=user,
        text=asked.text,
        history=asked.history,
        session_id=call.session_id,  # type: ignore[arg-type]  # resolve_call checked it
        call=call,
        language=language,
        said=await call_briefs.offered_dates(db, call, user),
    )
    first_ms: int | None = None
    tools: list[str] = []
    filler = ""  # spoken for this turn's first tool
    said = 0
    outcome = "ok"
    try:
        async with aclosing(core.run_turn(db, surfaces.VOICE_CALL, turn)) as events:
            async for event in events:
                match event:
                    case core.TextDelta(delta=delta):
                        piece = speakable(delta)
                        if filler and piece:
                            # The model opened with the filler just spoken.
                            piece = _without_echo(piece, filler)
                            filler = ""
                        if piece:
                            if first_ms is None:
                                first_ms = round((time.monotonic() - started) * 1000)
                            said += len(piece)
                            yield piece
                    case core.ToolStart(name=name):
                        if not tools and first_ms is None:
                            filler = _FILLERS.get(call.language, _FILLERS["en"]).get(name, "")
                            if filler:
                                first_ms = round((time.monotonic() - started) * 1000)
                                said += len(filler)
                                yield filler + " "
                        tools.append(name)
                    case core.TurnError(code=code, retriable=retriable):
                        outcome = code
                        yield (_SORRY if retriable else _CANT_GO_ON)[language]
        await db.commit()
    except (asyncio.CancelledError, GeneratorExit):
        outcome = "cut_off"  # the caller spoke over the reply
        raise
    finally:
        if tools:
            # Something on the call changed (even if the reply was cut
            # off): work the next turn's prompt out now, while the caller
            # listens, not when they have just spoken.
            _prepare_later(call.id)
        logger.info(
            "voice_turn %s",
            json.dumps(
                {
                    "call_id": str(call.id),
                    "kind": call.kind,
                    "language": call.language,
                    "outcome": outcome,
                    "first_text_ms": first_ms,
                    "ms": round((time.monotonic() - started) * 1000),
                    "tools": tools,
                    "chars": said,
                }
            ),
        )


async def _side_request(body: dict[str, Any]) -> AsyncGenerator[str, None]:
    """A request of Bolna's own (no call pointer): answered as asked."""
    messages = [
        {"role": m["role"], "content": _text(m.get("content"))}
        for m in body.get("messages") or []
        if isinstance(m, dict) and m.get("role") in ("system", "user", "assistant")
    ]
    logger.info(
        "voice_side_request %s",
        json.dumps(
            {
                "roles": [m["role"] for m in messages],
                "chars": sum(len(m["content"]) for m in messages),
                "tools": bool(body.get("tools")),
                "stream": bool(body.get("stream")),
            }
        ),
    )
    if not any(m["role"] == "user" for m in messages):
        messages.append({"role": "user", "content": "(Answer as instructed above.)"})
    request = gateway.Request(
        route="voice.agent",
        messages=messages,
        stream=True,
        temperature=0.0,
        max_output_tokens=int(body.get("max_tokens") or 200),
        surface="voice_call",
    )
    try:
        async with aclosing(gateway.stream(request, stub_text="")) as events:
            async for kind, value in events:
                if kind == "text":
                    yield value
    except gateway.GatewayError:
        logger.warning("voice_llm: a side request could not be answered", exc_info=True)


# ---------------------------------------------------------------------------
# OpenAI's wire format
# ---------------------------------------------------------------------------


def _chunk(completion_id: str, delta: dict[str, Any], finish: str | None = None) -> str:
    data = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": MODEL_ID,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


async def stream(body: dict[str, Any]) -> AsyncIterator[str]:
    """The reply as server-sent ``chat.completion.chunk`` lines."""
    completion_id = f"chatcmpl-{uuid.uuid4().hex}"
    yield _chunk(completion_id, {"role": "assistant", "content": ""})
    async with aclosing(reply(body)) as pieces:
        async for piece in pieces:
            yield _chunk(completion_id, {"content": piece})
    yield _chunk(completion_id, {}, "stop")
    if (body.get("stream_options") or {}).get("include_usage"):
        usage = {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": MODEL_ID,
            "choices": [],
            # The gateway's ledger has the real numbers; these keep
            # clients that expect the field working.
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        }
        yield f"data: {json.dumps(usage)}\n\n"
    yield "data: [DONE]\n\n"


async def complete(body: dict[str, Any]) -> dict[str, Any]:
    """The reply in one piece, for a request that didn't ask to stream."""
    text = ""
    async with aclosing(reply(body)) as pieces:
        async for piece in pieces:
            text += piece
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": MODEL_ID,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }
