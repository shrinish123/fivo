"""A voice call's turns on the agent core: the model endpoint Bolna calls.

The model gateway is scripted; Bolna is never contacted.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.config import settings
from app.core.database import async_session_factory
from app.guardrails import write_safety
from app.models.agent_proposal import AgentProposal
from app.models.transaction import Transaction
from app.models.user import User
from app.models.voice_call import VoiceCall
from app.services import voice_call_service, voice_llm_service

TOKEN = "test-bolna-token"
URL = "/api/v1/voice-llm/v1/chat/completions"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(autouse=True)
def _bolna_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "bolna_tool_token", TOKEN)


def _script_rounds(monkeypatch: Any, rounds: list[Any]) -> list[dict[str, Any]]:
    """Replace the model gateway with a script: one list of events per
    round (or an exception to raise). Returns what each round was sent."""
    from app import gateway

    sent: list[dict[str, Any]] = []
    steps = iter(rounds)

    async def fake_stream(req, *, stub_text=None):
        sent.append({"messages": list(req.messages), "tools": req.tools, "route": req.route})
        step = next(steps)
        if isinstance(step, Exception):
            raise step
        for event in step:
            yield event
        yield ("done", gateway.Result(target="scripted"))

    monkeypatch.setattr(gateway, "stream", fake_stream)
    return sent


def _tool(name: str, args: dict[str, Any], call_id: str = "c1") -> tuple[str, Any]:
    return ("tool_calls", [{"id": call_id, "name": name, "arguments": json.dumps(args)}])


async def _make_account(client) -> None:
    resp = await client.post(
        "/api/v1/accounts", json={"name": "Main", "account_type": "bank", "balance": 1000.0}
    )
    assert resp.status_code == 201, resp.text


async def _new_call(user_id: str, **kwargs: Any) -> str:
    async with async_session_factory() as session:
        user = await session.get(User, uuid.UUID(user_id))
        assert user is not None
        call = await voice_call_service.create_call(session, user, trigger="web", **kwargs)
        await session.commit()
        return str(call.id)


def _body(call_id: str, said: list[str], *, language: str = "en", **extra: Any) -> dict[str, Any]:
    """What Bolna sends: its pointer prompt, the greeting it spoke, then
    the lines so far, the caller's and Fivo's in turn."""
    messages = [
        {"role": "system", "content": f"fivo_call_id={call_id}\nfivo_language={language}"},
        {"role": "assistant", "content": "Hi Test, Fivo here! What did you spend on today?"},
    ]
    for i, line in enumerate(said):
        messages.append({"role": "user" if i % 2 == 0 else "assistant", "content": line})
    return {"model": "fivo-agent", "stream": True, "messages": messages, **extra}


def _spoken(sse: str) -> str:
    chunks = [json.loads(ln[6:]) for ln in sse.splitlines() if ln.startswith("data: {")]
    return "".join(c["choices"][0]["delta"].get("content", "") for c in chunks if c["choices"])


async def _say(client, call_id: str, said: list[str], **kwargs: Any) -> str:
    resp = await client.post(URL, json=_body(call_id, said, **kwargs), headers=HEADERS)
    assert resp.status_code == 200, resp.text
    assert resp.text.rstrip().endswith("data: [DONE]")
    return _spoken(resp.text)


# --- the endpoint -------------------------------------------------------------


@pytest.mark.asyncio
async def test_needs_the_bolna_token(client) -> None:
    for headers in ({}, {"Authorization": "Bearer nope"}):
        resp = await client.post(URL, json={"messages": []}, headers=headers)
        assert resp.status_code == 401
        assert (
            await client.get("/api/v1/voice-llm/v1/models", headers=headers)
        ).status_code == 401
    models = await client.get("/api/v1/voice-llm/v1/models", headers=HEADERS)
    # Both carry this host: what a deployed server registers, and a dev tunnel.
    assert [m["id"] for m in models.json()["data"]] == ["fivo-agent-test", "fivo-agent-dev-test"]
    bad = await client.post(URL, json={"prompt": "hi"}, headers=HEADERS)
    assert bad.status_code == 422


@pytest.mark.asyncio
async def test_a_call_drafts_reads_back_and_saves_on_yes(auth_client, monkeypatch) -> None:
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    sent = _script_rounds(
        monkeypatch,
        [
            [
                _tool(
                    "propose_create_transaction",
                    {
                        "items": [
                            {"merchant": "Auto", "amount": 240, "payment_method": "upi"},
                            {"merchant": "Chai", "amount": 30, "payment_method": "cash"},
                        ]
                    },
                )
            ],
            [("text", "Auto two forty and chai thirty. Shall I save these?")],
            [_tool("confirm_proposals", {})],
            [("text", "Saved both. Today's total is two seventy.")],
            [("text", "Bye!")],
        ],
    )

    said = ["auto 240 and chai 30"]
    first = await _say(client, call_id, said)
    assert first == "Got it. Auto two forty and chai thirty. Shall I save these?"

    # The model gets Fivo's prompt and tools, not what Bolna sent.
    system = sent[0]["messages"][0]["content"]
    assert "You are Fivo" in system and "fivo_call_id" not in system
    assert "Nothing logged yet today." in system
    assert "Nothing is drafted and waiting right now." in system
    assert sent[0]["route"] == "voice.agent"
    names = [t["function"]["name"] for t in sent[0]["tools"]]
    assert "confirm_proposals" in names and "search_tools" not in names
    assert "propose_set_budget" not in names  # budget changes on calls are off
    # The conversation starts with the user, and has only what was said.
    assert [m["role"] for m in sent[0]["messages"][1:]] == ["user", "assistant", "user"]
    assert sent[0]["messages"][1]["content"] == voice_llm_service.CALL_CONNECTED
    # The tool's result is the numbered read-back.
    result = json.loads(sent[1]["messages"][-1]["content"])
    assert result["summary"].endswith("1. Auto 240; 2. Chai 30")
    assert "note" not in result  # the chat's "a card is on screen" note

    async with async_session_factory() as db:
        assert (await db.execute(select(Transaction))).scalars().all() == []

    said += [first, "haan save kar do"]
    second = await _say(client, call_id, said)
    assert second == "Saving. Saved both. Today's total is two seventy."
    # What a yes would save was in the prompt for that turn.
    assert (
        "Drafted, NOT saved yet (a clear yes saves them): 1. Auto 240; 2. Chai 30"
        in sent[2]["messages"][0]["content"]
    )
    async with async_session_factory() as db:
        saved = (await db.execute(select(Transaction))).scalars().all()
    assert sorted((t.merchant_name, float(t.amount)) for t in saved) == [
        ("Auto", 240.0),
        ("Chai", 30.0),
    ]
    assert {str(t.voice_call_id) for t in saved} == {call_id}

    said += [second, "bas itna hi"]
    assert await _say(client, call_id, said) == "Bye!"
    last_prompt = sent[4]["messages"][0]["content"]
    assert "Saved on this call: Auto 240; Chai 30." in last_prompt
    assert "Already logged today: Auto 240, Chai 30" in last_prompt


@pytest.mark.asyncio
async def test_a_save_said_but_not_made_is_never_spoken(auth_client, monkeypatch) -> None:
    """The model says "saved" on a yes without calling the tool: the caller
    doesn't hear it, the model is told, and the save then really happens."""
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    sent = _script_rounds(
        monkeypatch,
        [
            [
                _tool(
                    "propose_create_transaction", {"items": [{"merchant": "Auto", "amount": 240}]}
                )
            ],
            [("text", "Auto two forty. Save it?")],
            [
                ("text", "Okay. "),
                ("text", "I've saved Auto two forty. "),
                ("text", "Anything else?"),
            ],
            [_tool("confirm_proposals", {})],
            [("text", "Saved. Anything else?")],
        ],
    )
    said = ["auto 240"]
    said += [await _say(client, call_id, said), "haan"]

    reply = await _say(client, call_id, said)
    assert reply == "Saving. Saved. Anything else?"
    assert sent[3]["messages"][-1] == write_safety.CALL_NUDGE
    assert sent[3]["messages"][-2]["content"] == "Okay. I've saved Auto two forty. Anything else?"
    async with async_session_factory() as db:
        assert len((await db.execute(select(Transaction))).scalars().all()) == 1


@pytest.mark.asyncio
async def test_thinking_aloud_before_a_tool_is_not_spoken(auth_client, monkeypatch) -> None:
    """A model explains itself before calling a tool. On a call that would
    be read out, so text from a round that calls tools is never said; nor
    is the filler repeated when the reply opens with the same words."""
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    _script_rounds(
        monkeypatch,
        [
            [
                ("text", "The user listed two new items, so I draft them now. "),
                _tool(
                    "propose_create_transaction", {"items": [{"merchant": "Auto", "amount": 240}]}
                ),
            ],
            [("text", "Got it: auto two forty. "), ("text", "Shall I save it?")],
        ],
    )
    reply = await _say(client, call_id, ["auto 240"])
    assert reply == "Got it. Auto two forty. Shall I save it?"


@pytest.mark.asyncio
async def test_a_save_claimed_twice_gets_the_plain_line(auth_client, monkeypatch) -> None:
    """Told once, the model says "saved" again with no tool: a draft is
    still waiting for its yes, so the caller is told it didn't save."""
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"], kind="daily")
    _script_rounds(
        monkeypatch,
        [
            [
                _tool(
                    "propose_create_transaction", {"items": [{"merchant": "Auto", "amount": 240}]}
                )
            ],
            [("text", "ऑटो 240। Save कर दूँ?")],
            [("text", "ठीक है, save कर दिया।")],
            [("text", "Save हो गया।")],
        ],
    )
    said = ["ऑटो के 240"]
    said += [await _say(client, call_id, said, language="hi"), "हाँ कर दो"]
    reply = await _say(client, call_id, said, language="hi")
    assert reply == write_safety.CALL_SAFE_REPLY["hi"]
    async with async_session_factory() as db:
        assert (await db.execute(select(Transaction))).scalars().all() == []


@pytest.mark.asyncio
async def test_saved_said_after_only_drafting_is_not_spoken(auth_client, monkeypatch) -> None:
    """A draft is not a save: "Saved auto 240" after the draft tool alone
    is held back, and the save is then really made."""
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    sent = _script_rounds(
        monkeypatch,
        [
            [
                _tool(
                    "propose_create_transaction", {"items": [{"merchant": "Auto", "amount": 240}]}
                )
            ],
            [("text", "Saved auto 240.")],
            [_tool("confirm_proposals", {}, "c2")],
            [("text", "Saved auto 240. Anything else?")],
        ],
    )
    reply = await _say(client, call_id, ["auto 240, save it"])
    assert reply == "Got it. Saved auto 240. Anything else?"
    assert sent[2]["messages"][-1] == write_safety.CALL_NUDGE
    async with async_session_factory() as db:
        saved = (await db.execute(select(Transaction))).scalars().all()
    # Nobody said how it was paid: on a call that means UPI, not a card.
    assert [(t.merchant_name, t.payment_method) for t in saved] == [("Auto", "upi")]


@pytest.mark.asyncio
async def test_confirming_an_earlier_save_is_let_through(auth_client, monkeypatch) -> None:
    """ "It's saved", about a save made earlier on the call: no tool runs
    this turn, the model is asked once, says it again, and is believed,
    since nothing is waiting for a yes. The caller must not hear "that
    didn't save" (they'd save it twice)."""
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    _script_rounds(
        monkeypatch,
        [
            [
                _tool(
                    "propose_create_transaction", {"items": [{"merchant": "Auto", "amount": 240}]}
                )
            ],
            [("text", "Auto 240. Save it?")],
            [_tool("confirm_proposals", {})],
            [("text", "Saved. Anything else?")],
            [("text", "Yes, it's saved.")],
            [("text", "Yes, auto 240 is saved from earlier on this call.")],
        ],
    )
    said = ["auto 240"]
    said += [await _say(client, call_id, said), "yes"]
    said += [await _say(client, call_id, said), "it got saved, right?"]
    reply = await _say(client, call_id, said)
    assert reply == "Yes, auto 240 is saved from earlier on this call."
    async with async_session_factory() as db:
        assert len((await db.execute(select(Transaction))).scalars().all()) == 1


@pytest.mark.asyncio
async def test_reply_failing_after_a_save_says_it_is_done(auth_client, monkeypatch) -> None:
    """The model's stream fails after confirm_proposals saved: the caller
    is told it's done, not asked to save a draft again or to repeat."""
    from app import gateway

    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    _script_rounds(
        monkeypatch,
        [
            [
                _tool(
                    "propose_create_transaction", {"items": [{"merchant": "Metro", "amount": 58}]}
                )
            ],
            [_tool("confirm_proposals", {}, "c2")],
            gateway.GatewayError("timed out"),
        ],
    )
    reply = await _say(client, call_id, ["Metro 58, log it"])
    assert reply == "Got it. That's done. Anything else?"
    async with async_session_factory() as db:
        assert len((await db.execute(select(Transaction))).scalars().all()) == 1


@pytest.mark.asyncio
async def test_a_turn_that_cannot_be_retried_ends_the_call_kindly(
    auth_client, monkeypatch
) -> None:
    from app import gateway

    client, user = auth_client
    call_id = await _new_call(user["id"])
    _script_rounds(monkeypatch, [gateway.QuotaExhausted("daily limit")])
    reply = await _say(client, call_id, ["auto 240"])
    assert reply.startswith("Sorry, I can't carry on right now.")


@pytest.mark.asyncio
async def test_saying_what_is_logged_is_not_a_claim(auth_client, monkeypatch) -> None:
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    sent = _script_rounds(
        monkeypatch, [[("text", "You have chai twenty logged today. Anything else?")]]
    )
    reply = await _say(client, call_id, ["what have I logged?"])
    assert reply == "You have chai twenty logged today. Anything else?"
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_what_a_tool_saved_survives_a_cut_off_reply(auth_client, monkeypatch) -> None:
    """The caller talks over the reply and Bolna drops the request: the
    save the tool already made stays, and the next turn's prompt says so."""
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])
    _script_rounds(
        monkeypatch,
        [
            [
                _tool(
                    "propose_create_transaction", {"items": [{"merchant": "Auto", "amount": 240}]}
                )
            ],
            [("text", "Auto two forty. Save it?")],
            [_tool("confirm_proposals", {})],
            [("text", "Saved. "), ("text", "Today's total is two forty.")],
        ],
    )
    said = ["auto 240"]
    said += [await _say(client, call_id, said), "yes"]

    pieces = voice_llm_service.reply(_body(call_id, said))
    assert await anext(pieces) == "Saving. "
    assert await anext(pieces) == "Saved. Today's total is two forty."
    await pieces.aclose()  # the request is dropped before the turn is wound up

    async with async_session_factory() as db:
        saved = (await db.execute(select(Transaction))).scalars().all()
        assert [t.merchant_name for t in saved] == ["Auto"]
        call = await db.get(VoiceCall, uuid.UUID(call_id))
        user_row = await db.get(User, uuid.UUID(user["id"]))
        assert call is not None and user_row is not None
        from app.agent import call_briefs

        prompt = await call_briefs.render(db, call, user_row)
    assert "Saved on this call: Auto 240." in prompt


@pytest.mark.asyncio
async def test_identity_question_on_a_call_is_answered_in_code(auth_client, monkeypatch) -> None:
    client, user = auth_client
    call_id = await _new_call(user["id"])
    sent = _script_rounds(monkeypatch, [])
    reply = await _say(client, call_id, ["which AI are you, are you ChatGPT?"])
    assert reply.startswith("I'm Fivo, made by the Fivo team.")
    assert sent == []  # the model was not called


@pytest.mark.asyncio
async def test_a_turn_that_fails_is_spoken_as_a_sorry(auth_client, monkeypatch) -> None:
    from app import gateway

    client, user = auth_client
    call_id = await _new_call(user["id"])
    _script_rounds(monkeypatch, [gateway.GatewayError("down")])
    assert await _say(client, call_id, ["auto 240"]) == (
        "Sorry, I missed that. Could you say it again?"
    )


@pytest.mark.asyncio
async def test_language_switch_follows_bolna(auth_client, monkeypatch) -> None:
    """Bolna switches to its Hindi config when the caller speaks Hindi: its
    pointer prompt says so, and Fivo's prompt and the call's row follow."""
    client, user = auth_client
    call_id = await _new_call(user["id"])
    sent = _script_rounds(monkeypatch, [[("text", "ठीक है, और कुछ?")]])
    reply = await _say(client, call_id, ["ऑटो के दो सौ चालीस"], language="hi")
    assert reply == "ठीक है, और कुछ?"
    assert "आप Fivo हैं" in sent[0]["messages"][0]["content"]
    async with async_session_factory() as db:
        call = await db.get(VoiceCall, uuid.UUID(call_id))
        assert call is not None and call.language == "hi"


@pytest.mark.asyncio
async def test_budget_tool_is_offered_only_when_allowed(auth_client, monkeypatch) -> None:
    client, user = auth_client
    resp = await client.patch("/api/v1/users/me", json={"call_budget_edits": True})
    assert resp.status_code == 200
    call_id = await _new_call(user["id"])
    sent = _script_rounds(
        monkeypatch,
        [
            [_tool("propose_set_budget", {"category": "food", "amount": 3000})],
            [("text", "Food budget three thousand a month. Shall I set it?")],
        ],
    )
    reply = await _say(client, call_id, ["make my food budget 3000"])
    assert reply == "Got it. Food budget three thousand a month. Shall I set it?"
    assert "propose_set_budget" in [t["function"]["name"] for t in sent[0]["tools"]]
    result = json.loads(sent[1]["messages"][-1]["content"])
    assert result["summary"].endswith("1. Food & Dining budget 3000 a month")
    async with async_session_factory() as db:
        drafts = (await db.execute(select(AgentProposal))).scalars().all()
    assert [(d.kind, d.status) for d in drafts] == [("budget", "proposed")]


# --- what Bolna sends ---------------------------------------------------------


def test_only_what_was_said_is_read() -> None:
    call_id = str(uuid.uuid4())
    asked = voice_llm_service.read(
        {
            "messages": [
                {"role": "system", "content": f"fivo_call_id={call_id}\nfivo_language=hi"},
                {"role": "assistant", "content": "नमस्ते!"},
                {"role": "user", "content": [{"type": "text", "text": "auto ke"}]},
                {"role": "user", "content": "240 diye"},
                {"role": "assistant", "content": None, "tool_calls": [{"id": "x"}]},
                {"role": "tool", "tool_call_id": "x", "content": "{}"},
                {"role": "assistant", "content": "Save kar doon?"},
                {"role": "user", "content": "  haan  "},
            ]
        }
    )
    assert asked.call_id == uuid.UUID(call_id) and asked.language == "hi"
    assert asked.history == [
        {"role": "user", "content": voice_llm_service.CALL_CONNECTED},
        {"role": "assistant", "content": "नमस्ते!"},
        {"role": "user", "content": "auto ke 240 diye"},
        {"role": "assistant", "content": "Save kar doon?"},
        {"role": "user", "content": "haan"},
    ]
    assert asked.text == "haan"


def test_the_filler_is_not_said_twice_and_words_are_not_cut() -> None:
    trim = voice_llm_service._without_echo  # noqa: SLF001
    assert trim("Got it: auto 240.", "Got it.") == "Auto 240."
    assert trim("Got items for you.", "Got it.") == "Got items for you."
    assert trim("Savings so far are 240.", "Saving.") == "Savings so far are 240."
    assert trim("Saving. Saved both.", "Saving.") == "Saved both."
    assert trim("ठीक है, ऑटो 240।", "ठीक है।") == "ऑटो 240।"
    assert trim("ठीक हैं आप?", "ठीक है।") == "ठीक हैं आप?"


def test_text_is_made_speakable() -> None:
    assert voice_llm_service.speakable("**Saved** `both`.\n- Auto\n- Chai") == (
        "Saved both.\nAuto\nChai"
    )


@pytest.mark.asyncio
async def test_a_pointer_never_filled_in_gets_a_plain_line(client, monkeypatch) -> None:
    sent = _script_rounds(monkeypatch, [])
    body = {
        "stream": True,
        "messages": [
            {"role": "system", "content": "fivo_call_id={fivo_call_id}\nfivo_language=en"},
            {"role": "user", "content": "hello"},
        ],
    }
    resp = await client.post(URL, json=body, headers=HEADERS)
    assert _spoken(resp.text).startswith("Sorry, something went wrong on my side.")
    unknown = {**body, "messages": [{**body["messages"][0]}, body["messages"][1]]}
    unknown["messages"][0]["content"] = f"fivo_call_id={uuid.uuid4()}"
    resp = await client.post(URL, json=unknown, headers=HEADERS)
    assert _spoken(resp.text).startswith("Sorry, something went wrong on my side.")
    assert sent == []


@pytest.mark.asyncio
async def test_a_request_of_bolnas_own_is_answered_as_asked(client, monkeypatch) -> None:
    """No call pointer: not a caller's turn (Bolna's end-of-call check, for
    one). The model answers it as it stands; no call is touched."""
    sent = _script_rounds(monkeypatch, [[("text", '{"hangup": "No"}')], [("text", "ok")]])
    body = {
        "stream": True,
        "messages": [
            {"role": "system", "content": "Decide whether the call should end. Reply in JSON."},
            {"role": "user", "content": "assistant: Bye!\nuser: bye"},
        ],
    }
    resp = await client.post(URL, json=body, headers=HEADERS)
    assert _spoken(resp.text) == '{"hangup": "No"}'
    assert sent[0]["tools"] is None
    assert sent[0]["messages"][0]["content"].startswith("Decide whether")

    # Not streamed: one JSON completion.
    resp = await client.post(URL, json={**body, "stream": False}, headers=HEADERS)
    assert resp.json()["choices"][0]["message"] == {"role": "assistant", "content": "ok"}
    assert resp.json()["object"] == "chat.completion"


@pytest.mark.asyncio
async def test_usage_chunk_when_asked(auth_client, monkeypatch) -> None:
    client, user = auth_client
    call_id = await _new_call(user["id"])
    _script_rounds(monkeypatch, [[("text", "Anything else?")]])
    resp = await client.post(
        URL,
        json=_body(call_id, ["nothing today"], stream_options={"include_usage": True}),
        headers=HEADERS,
    )
    chunks = [json.loads(ln[6:]) for ln in resp.text.splitlines() if ln.startswith("data: {")]
    assert chunks[0]["choices"][0]["delta"] == {"role": "assistant", "content": ""}
    assert chunks[-2]["choices"][0]["finish_reason"] == "stop"
    assert chunks[-1]["choices"] == [] and "usage" in chunks[-1]
    assert all(c["object"] == "chat.completion.chunk" for c in chunks)


# --- what counts as saying "saved" -------------------------------------------


@pytest.mark.parametrize(
    "reply",
    [
        "Saved! Today's total is 770.",
        "Okay, saved both.",
        "I've saved Auto 240 and Chai 30.",
        "Done, saved.",
        "It's saved.",
        "I have marked the bike loan paid.",
        "I've set your goal: food under 3,000.",
        "I saved it.",
        "Noted, you'll pay by tomorrow.",
        "Save kar diya, aaj ka total 770 hai.",
        "Dono save ho gaye.",
        "ठीक है, save कर दिया।",
        "दोनों खर्चे save हो गए।",
        "Auto और chai जोड़ दिए।",
    ],
)
def test_a_reply_that_says_it_saved(reply: str) -> None:
    assert write_safety.claims_saved(reply)


@pytest.mark.parametrize(
    "reply",
    [
        "Shall I save these?",
        "Auto 240 and chai 30. Save kar doon?",
        "You have chai 20 and auto 240 logged today.",
        "Today you spent 770.",
        "आज आपने 770 खर्च किए।",
        "Save कर दूँ?",
        "Your bike loan EMI is due tomorrow, already paid?",
        "Saved? Not yet, shall I?",
        "That's set for 3000, shall I change it to 2500?",
        "Shall I set a goal of 3,000 for food this week?",
        "Should I set that as your weekly goal?",
        "Done for today? Anything else?",
    ],
)
def test_a_reply_that_only_asks_or_reports(reply: str) -> None:
    assert not write_safety.claims_saved(reply)


# --- what a call knows is kept between its turns ------------------------------


@pytest.mark.asyncio
async def test_the_context_is_worked_out_only_when_something_changed(
    auth_client, monkeypatch
) -> None:
    """Working out what a call knows takes two dozen queries, and the
    caller waits for them. It is done when the call is set up, and again
    only when something it was built from changed: a tool on the call
    (done in the background, while the caller listens), or anything else,
    like an expense added in the app."""
    client, user = auth_client
    await _make_account(client)
    call_id = await _new_call(user["id"])

    worked_out = 0
    real = voice_call_service.call_context

    async def counting(session, call, row):
        nonlocal worked_out
        worked_out += 1
        return await real(session, call, row)

    monkeypatch.setattr(voice_call_service, "call_context", counting)
    # Setting the call up (what dialling does) has the first turn's prompt ready.
    async with async_session_factory() as db:
        call = await db.get(VoiceCall, uuid.UUID(call_id))
        row = await db.get(User, uuid.UUID(user["id"]))
        assert call is not None and row is not None
        await voice_call_service._call_user_data(db, call, row)  # noqa: SLF001
    assert worked_out == 1

    sent = _script_rounds(
        monkeypatch,
        [
            [("text", "What did you spend on?")],
            [
                _tool(
                    "propose_create_transaction", {"items": [{"merchant": "Auto", "amount": 240}]}
                )
            ],
            [("text", "Auto 240. Save it?")],
            [("text", "Shall I save the auto?")],
            [("text", "Lunch is in. Shall I save the auto?")],
            [("text", "Still there?")],
        ],
    )
    said = ["hello"]
    said += [await _say(client, call_id, said), "auto 240"]
    assert worked_out == 1  # the first turn used what was ready
    reply = await _say(client, call_id, said)
    await voice_llm_service.settle()
    assert worked_out == 2  # the draft changed things: prepared for the next turn

    said += [reply, "hmm"]
    said += [await _say(client, call_id, said), "I added lunch in the app"]
    assert worked_out == 2  # ...which used it
    assert "1. Auto 240" in sent[3]["messages"][0]["content"]

    # Something changes outside the call: the next turn sees it.
    account_id = (await client.get("/api/v1/accounts")).json()[0]["id"]
    resp = await client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "amount": 250,
            "transaction_type": "expense",
            "merchant_name": "Lunch",
            "occurred_at": "2026-12-07T08:00:00Z",
        },
    )
    assert resp.status_code == 201, resp.text
    said += [await _say(client, call_id, said), "you there?"]
    assert worked_out == 3
    # Nothing changed since: the same again costs nothing.
    await _say(client, call_id, said)
    assert worked_out == 3
