"""The fact check (D4): does the user's message give the agent something to
keep in mind for the rest of the chat?

The agent can call ``remember`` itself; this catches what it doesn't. It
starts with the turn, from the user's message and the agent's last line,
so it adds no wait, and its answer is kept only when the agent saved
nothing itself that turn.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass

from app import gateway
from app.models.chat_fact import ChatFact
from app.services import fact_service

logger = logging.getLogger(__name__)

ROUTE = "chat.facts"

PROMPT = """\
You read one message a user sent to Fivo, a personal-finance assistant, with Fivo's \
last line before it and the notes Fivo already keeps for this chat. Decide whether the \
message gives Fivo something new to keep in mind for the rest of the chat.

Keep it only when the message does one of these:
- "correction": says something said earlier was wrong: a figure, a category, a date, \
whether something counts ("actually it was 3,500", "the BigBasket one wasn't food", \
"don't count the Amazon order, she's paying me back").
- "plan": sets an amount aside, gives a target or limit, or says what they mean to do \
with money ("keeping 500 aside for a gift", "I want food under 4,000").
- "rule": says how Fivo should answer from now on ("leave rent out of my spending", \
"keep answers short").

Do not keep: questions, asks to log, change or delete a transaction or budget (Fivo \
drafts those), greetings, thanks, yes or no, small talk, or something already in the \
notes in the same words.

"text" is the note, short, in the user's terms, with every figure exactly as they gave \
it; add what it corrects when that is clear ("Goa trip set-aside is 3,500, not \
3,000"). "replaces" is the id of the note this one corrects or updates, or null. \
"every_chat" is true only when they say it holds always or in every chat.

Reply with JSON only:
{"keep": true or false, "kind": "correction" | "plan" | "rule", "text": "...", \
"replaces": null, "every_chat": false}"""


@dataclass(frozen=True)
class Found:
    kind: str
    text: str
    replaces: str | None
    every_chat: bool


async def check(
    agent_line: str,
    user_text: str,
    facts: Sequence[ChatFact],
    *,
    user_id: str,
    turn_id: str,
) -> Found | None:
    """What to keep from ``user_text``, or None (nothing to keep, or the
    check failed: a missed note is better than a turn that fails)."""
    notes = "\n".join(f"- [{fact_service.short_id(f)}] {f.text}" for f in facts) or "(none)"
    req = gateway.Request(
        route=ROUTE,
        messages=[
            {"role": "system", "content": PROMPT},
            {
                "role": "user",
                "content": (
                    f"Notes Fivo keeps:\n{notes}\n\nFivo's last line:\n{agent_line or '(none)'}"
                    f"\n\nThe user's message:\n{user_text}"
                ),
            },
        ],
        json_mode=True,
        max_output_tokens=300,
        temperature=0,
        user_id=user_id,
        surface="chat",
        turn_id=turn_id,
    )
    try:
        result = await gateway.complete(req)
        data = json.loads(result.text)
    except (gateway.GatewayError, json.JSONDecodeError, TypeError):
        logger.warning("fact check: no answer", exc_info=True)
        return None
    if not isinstance(data, dict) or data.get("keep") is not True:
        return None
    text = " ".join(str(data.get("text") or "").split())
    kind = data.get("kind")
    if len(text) < 2 or kind not in fact_service.KINDS:
        return None
    replaces = data.get("replaces")
    return Found(
        kind=str(kind),
        text=text[:300],
        replaces=str(replaces) if replaces else None,
        every_chat=data.get("every_chat") is True,
    )
