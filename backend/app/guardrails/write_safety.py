"""Stops the agent claiming a change it never drafted.

Every change goes through a propose_* tool, which puts a draft card on
screen; nothing is saved until the user taps Save. A model can still
*say* "your salary of ₹85,000 has been added" without calling any tool:
gpt-oss-20b did exactly that in the tool-description eval of 30 Nov 2026.
Prompt rules don't prevent it, so this check runs in code.

On a turn that asks for a change, the agent core holds the reply back
while no draft exists yet, so it can be checked. If the reply claims a
change (or a draft) and no propose_* tool succeeded this turn, the model
gets one nudge to actually draft it; if it claims again, the user gets
``SAFE_REPLY`` instead.
"""

from __future__ import annotations

import re
from typing import Any

# Messages that ask for a change: add, edit, delete, set, pause, spread...
_WRITE_INTENT = re.compile(
    r"\b(log|add|record|note|spent|paid|pay|bought|buy|got|received|earned|salary|"
    r"refund|change|edit|update|fix|correct|rename|delete|remove|undo|set|create|"
    r"make|cap|limit|pause|resume|cancel|stop|spread|distribute|split|move|"
    r"kar\s*(do|de|diya|dena)|diy[ae]|liy[ae]|bhar[ae]|daal\s*do)\b"
    # An amount ("Swiggy 450") usually means "log this". A question with a
    # number only loses streaming, never its answer.
    r"|\b\d{2,}\b",
    re.IGNORECASE,
)

_DONE_VERBS = (
    r"added|logged|saved|recorded|created|updated|changed|edited|deleted|removed|"
    r"paused|resumed|cancell?ed|spread|distributed|moved|put"
)
# Replies that say a change happened (or that a draft exists).
_CLAIM = re.compile(
    rf"\b(has|have)\s+been\s+({_DONE_VERBS}|set)\b"
    rf"|\b(i've|i\s+have|i)\s+(just\s+|now\s+)?({_DONE_VERBS}|set\s+up|drafted)\b"
    rf"|\b(is|are)\s+(now\s+)?(saved|logged|recorded|added|updated|deleted|paused|cancell?ed)\b"
    r"|\bdraft\s+(is\s+)?ready\b|\bconfirmation\s+card\b|\bready\s+to\s+(review|save)\b"
    r"|\b(kar|kr)\s+(diya|di|dia)\b|\bho\s+gaya\b",
    re.IGNORECASE,
)

NUDGE: dict[str, Any] = {
    "role": "user",
    "content": (
        "(Check: nothing has been saved or drafted. No propose_* tool ran this "
        "turn. If I asked to add or change something, call the right propose_* "
        "tool now; if details are missing, ask me for them. Don't say it's done.)"
    ),
}

SAFE_REPLY = (
    "I haven't saved anything yet. Tell me what to add or change, with the "
    "amount, and I'll put a draft on screen for you to save."
)


# A question about what is already there ("what did I just add?", "did
# you save it?") is not a request to change anything, though it uses the
# same verbs. A polite request ("can you add...") still is one, and so is
# anything with an amount in it.
_ASKS_ABOUT_STATE = re.compile(
    r"^\W*((and|so|but|also|ok|okay|hey|wait|um+|uh+|accha|acha|aur|toh)\W+)*"
    r"(what|which|when|where|who|why|how|did|do|does|have|has|is|are|was|were"
    r"|kya|kab|kahan|kaun|kitn[aei]|क्या|कब|कहाँ|कहां|कौन|कितन[ाेी])\b",
    re.IGNORECASE,
)
_AMOUNT = re.compile(r"\b\d{2,}\b")


def wants_change(user_text: str) -> bool:
    if _ASKS_ABOUT_STATE.search(user_text) and not _AMOUNT.search(user_text):
        return False
    return bool(_WRITE_INTENT.search(user_text))


def claims_change(reply: str) -> bool:
    return bool(_CLAIM.search(reply))
