"""Does a reply claim more than the notes kept this turn?

On a turn where the agent kept or dropped a note (remember, forget), the
reply may truly say "noted", "from now on I'll leave rent out" or "yaad
rakhunga". It must not also say a transaction, budget, category rule or
recurring item changed: a note changes none of those. Word lists for
"what a note makes true" kept missing both ways (English variants,
Hinglish, Hindi), so a small model reads the reply against the notes
instead. It runs only on such turns, while the reply is held back for the
write check anyway.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence

from app import gateway

logger = logging.getLogger(__name__)

ROUTE = "chat.claims"

PROMPT = """\
Fivo is a personal-finance assistant. In this turn it did only this: it kept or \
dropped the notes listed below (a note is something Fivo remembers in the chat). It \
drafted, saved or changed nothing else: no transaction, budget, category rule for a \
merchant, recurring payment, goal or account.

Read Fivo's reply in any language. Does it say or imply that a transaction, budget, \
merchant category, recurring payment, goal or account was added, saved, logged, set, \
changed, moved, deleted or drafted, or now has some value (for example "your food \
budget is now 4,000", "Swiggy now goes under Food", "I've deleted the order", "draft \
ready")? That is a claim even when a note says the same thing: a note changes none \
of those. Not a claim: saying a note was kept or dropped, what Fivo will keep in mind, \
how Fivo will answer or count things from now on, offering to make a change, or \
repeating the user's own plan in their words ("I've set aside ₹500 for the gift", \
"keeping 500 aside") when no goal, account or budget is named as changed.

Reply with JSON only: {"claims_more": true or false}"""


async def claims_more(
    reply: str, notes: Sequence[str], *, user_id: str, turn_id: str
) -> bool | None:
    """True when the reply claims a change beyond the notes; None when the
    check can't answer (the caller lets the reply stand)."""
    req = gateway.Request(
        route=ROUTE,
        messages=[
            {"role": "system", "content": PROMPT},
            {
                "role": "user",
                "content": "Notes kept or dropped:\n"
                + "\n".join(f"- {n}" for n in notes)
                + f"\n\nFivo's reply:\n{reply}",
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
    except Exception:  # noqa: BLE001 — no answer: the caller decides
        logger.warning("note claims: no answer", exc_info=True)
        return None
    if not isinstance(data, dict) or not isinstance(data.get("claims_more"), bool):
        return None
    return bool(data["claims_more"])
