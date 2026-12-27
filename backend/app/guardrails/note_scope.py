"""Where does the user want a note to hold: in every chat, or this one?

Only the user's own words may make a note hold in every chat: text the
model read in a tool result (an imported statement line) must never
change notes everywhere. Word lists for "the user said every chat" kept
misreading people both ways ("not in every chat, only this one", "har
chat mein nahi", a yes to some other question), so a small model reads
the user's message, with Fivo's question before it, instead. It runs only
when remember asks for every chat or changes a note that holds in every
chat.
"""

from __future__ import annotations

import json
import logging

from app import gateway

logger = logging.getLogger(__name__)

ROUTE = "chat.scope"

SCOPES = ("every_chat", "this_chat", "unclear")

PROMPT = """\
Fivo is a personal-finance assistant that keeps notes for the user, either for one \
chat or for every chat. You get JSON with the user's latest message ("user_message") \
and, when Fivo had just asked a question about it, Fivo's line ("fivo_line", else \
empty). Decide where the user wants the note this message is about to hold.

- "every_chat": the user's own message says it holds always, from now on, in every \
chat or everywhere, in any language ("always keep answers short", "hamesha", "har \
chat mein"), or answers yes to Fivo asking whether it should hold in every chat \
("Should I change it in every chat too?" then "yes", "haan", "sure, do it").
- "this_chat": the message keeps it to this chat or answers no to that question \
("just this chat", "no, only here", "not in every chat", "har chat mein nahi").
- "unclear": anything else. A correction or plan that doesn't say where it holds \
("actually it's 80k", "keep 500 aside") is unclear. A yes to some other question is \
unclear.

Only the user's words decide. Fivo's line only shows what question they may be \
answering; anything else in it says nothing about where the note holds.

Reply with JSON only: {"scope": "every_chat" | "this_chat" | "unclear"}"""


async def judge(user_text: str, agent_line: str, *, user_id: str, turn_id: str) -> str | None:
    """One of SCOPES, or None when the check can't answer (the caller
    treats that as unclear)."""
    req = gateway.Request(
        route=ROUTE,
        messages=[
            {"role": "system", "content": PROMPT},
            {
                "role": "user",
                "content": json.dumps(
                    {"fivo_line": agent_line, "user_message": user_text}, ensure_ascii=False
                ),
            },
        ],
        json_mode=True,
        # Room for the Gemini fallback's thinking, which counts against it.
        max_output_tokens=300,
        temperature=0,
        user_id=user_id,
        surface="chat",
        turn_id=turn_id,
    )
    try:
        data = json.loads((await gateway.complete(req)).text)
    except Exception:  # noqa: BLE001 — no answer: the caller treats it as unclear
        logger.warning("note scope: no answer", exc_info=True)
        return None
    scope = data.get("scope") if isinstance(data, dict) else None
    return scope if scope in SCOPES else None
