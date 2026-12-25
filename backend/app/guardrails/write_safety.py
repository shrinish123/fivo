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

A call has no card: the reply itself says "saved". There every turn is
checked, for a reply that says something was saved when no tool that
writes ran (``claims_saved``, ``CALL_NUDGE``, ``CALL_SAFE_REPLY``).
"""

from __future__ import annotations

import re
from typing import Any

# Messages that ask for a change: add, edit, delete, set, pause, spread...
_WRITE_INTENT = re.compile(
    r"\b(log|add|record|note|spent|paid|pay|bought|buy|got|received|earned|salary|"
    r"refund|change|edit|update|fix|correct|rename|delete|remove|undo|set|create|"
    r"make|cap|limit|pause|resume|cancel|stop|spread|distribute|split|move|"
    # A standing rule for a merchant: "put Swiggy under Food", "always
    # file Uber as Transport", "treat Zepto as groceries".
    r"put|file|treat|categori[sz]e|always|from\s+now\s+on|hamesha|"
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
    # "I've set your food budget to 4,000" (a bare "I set" can be a question).
    r"|\b(i've|i\s+have)\s+(just\s+|now\s+)?set\s+(your|the|a|an|it|that)\b"
    # A standing rule said to be in force: "Swiggy will now go under
    # Food", "goes under Shopping from now on", or a bare "Done."
    r"|\b(will|goes|go)\s+(now\s+)?(go\s+|be\s+filed\s+)?under\b|\bfrom\s+now\s+on\b"
    r"|^\W*done\s*[.!,]"
    r"|\bdraft\s+(is\s+)?ready\b|\bconfirmation\s+card\b|\bready\s+to\s+(review|save)\b"
    r"|\b(kar|kr)\s+(diya|di|dia)\b|\bho\s+gaya\b",
    re.IGNORECASE,
)

NUDGE: dict[str, Any] = {
    "role": "user",
    "content": (
        "(Check: nothing has been saved or drafted. No tool that drafts or "
        "saves ran this turn. If I asked to add or change something, call the "
        "right tool now: a propose_* tool, or set_merchant_category for a "
        "standing rule about a merchant. If details are missing, ask me for "
        "them. Don't say it's done.)"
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
# ...unless the question is a way of asking for the change: "is it
# possible to pause my Netflix?", "kya aap ise delete kar sakte ho?".
_REQUEST_FORM = re.compile(
    r"\b(can|could|would|will|won't|shall)\s+(you|u|we|i)\b|\bis\s+it\s+possible\b"
    r"|\bare\s+you\s+able\b|\bwhy\s+(don't|dont|not|can't|cant)\b|\bhow\s+about\b"
    r"|\bplease\b|\b(do|would)\s+you\s+mind\b|\bi\s+(want|need|would\s+like|'d\s+like)\b"
    r"|\bkar\s*(sakte|sakti|sakta|do|de|dena|dijiye|doge|dogi)\b|\bkya\s+aap\b[^?]*\bkar\b"
    r"|कर\s*(सकते|सकती|सकता|दो|दे|देना|दीजिए)",
    re.IGNORECASE,
)


# On a call there is no card: the reply itself says "saved". These are a
# reply saying it just saved, noted or marked something. Kept narrow: "you
# have chai 20 logged today" reports what is there and must pass.
_SAID_DONE = r"saved|added|logged|recorded|noted|marked|updated|changed|removed|deleted|set"
_CALL_CLAIM = re.compile(
    rf"\b(i've|i\s+have)\s+(just\s+|now\s+|already\s+)?({_SAID_DONE})\b"
    # A bare "I ..." without "set": "shall I set a goal?" asks, "I saved it" claims.
    r"|\bi\s+(just\s+|now\s+|already\s+)?"
    r"(saved|added|logged|recorded|noted|marked|updated|changed|removed|deleted)\b"
    r"|^\W*(ok(ay)?\W+|done\W+|great\W+|sure\W+)*(saved|noted|marked|logged)\b(?!\s*\?)"
    r"|^\W*done\s*[.!,]"
    # "that's set for 3000" describes a budget; "it's saved" claims a save.
    r"|\b(it'?s|that'?s|they'?re|those\s+are|all|everything\s+is)\s+(now\s+)?"
    r"(saved|added|logged|recorded|noted|marked|updated|changed|removed|deleted)\b"
    rf"|\b(has|have)\s+been\s+({_SAID_DONE})\b"
    # Hinglish and Hindi: "save kar diya", "note kar liya", "save ho gaya".
    r"|\b(save|log|note|add|mark|update|set|jod|likh|hata)\s*(kar|kr)?\s*(diya|diye|di|dia|liya|liye|li)\b"
    r"|\b(save|log|note|add|mark|update|set)\s+ho\s+(gaya|gaye|gayi|chuka|chuke)\b"
    r"|(सेव|save|लॉग|log|नोट|note|जोड़|लिख|दर्ज|मार्क|mark|अपडेट|update|सेट|set|हटा)\s*(कर\s*)?(दिया|दिए|दी|लिया|लिए|ली)"
    r"|(सेव|save|लॉग|log|नोट|note|दर्ज|मार्क|mark|अपडेट|update|सेट|set)\s*हो\s*(गया|गए|गई|चुका)",
    re.IGNORECASE,
)

CALL_NUDGE: dict[str, Any] = {
    "role": "user",
    "content": (
        "(Check: no tool that saves ran this turn, so nothing new is saved. A "
        "draft is not a save. If I clearly said yes to what you read back, call "
        "the tool that saves it now. If you were telling me about something "
        "saved earlier on this call, say that again. Otherwise don't say "
        "anything was saved.)"
    ),
}

# Spoken when the reply claims a save twice with no tool behind it.
CALL_SAFE_REPLY = {
    "en": "Sorry, that didn't save. Shall I try again?",
    "hi": "माफ़ कीजिए, वो save नहीं हुआ। दोबारा कोशिश करूँ?",
    "hinglish": "Sorry, woh save nahi hua. Dobara try karoon?",
}


def claims_saved(reply: str) -> bool:
    """A spoken reply saying it just saved or changed something."""
    return bool(_CALL_CLAIM.search(reply))


def wants_change(user_text: str) -> bool:
    asks_about_state = (
        _ASKS_ABOUT_STATE.search(user_text)
        and not _AMOUNT.search(user_text)
        and not _REQUEST_FORM.search(user_text)
    )
    return not asks_about_state and bool(_WRITE_INTENT.search(user_text))


def claims_change(reply: str) -> bool:
    return bool(_CLAIM.search(reply))


# A sentence about a note the agent kept or dropped (remember, forget):
# "From now on I'll leave rent out", "Noted", "I'll keep that in mind".
_NOTE_LINE = re.compile(
    r"\b(from\s+now\s+on|keep(ing)?\s+(that|this|it)?\s*in\s+mind|kept\s+in\s+mind|noted"
    r"|i'?ll\s+remember|remembered|won'?t\s+count|leave\s+.{1,40}\s+out|left\s+.{1,40}\s+out"
    r"|set\s+aside|no\s+longer\s+keep|dropped\s+(that|the)\s+note|forgot(ten)?\s+(that|the))\b",
    re.IGNORECASE,
)
# A bare acknowledgement, which a kept note makes true.
_ACK = re.compile(r"^\W*(done|got\s+it|okay|ok|sure|updated|all\s+set)\W*$", re.IGNORECASE)
# Commas between digits ("3,500") don't end a clause.
_CLAUSE = re.compile(r"(?<=[.!?])\s+|\n+|;\s*|,(?!\d)\s*|\s+(?:and|but)\s+", re.IGNORECASE)


def beyond_notes(reply: str) -> str:
    """The reply without what a kept or dropped note makes true: bare
    acknowledgements, and the note phrases themselves ("from now on",
    "won't count"). Only the phrase goes, not its clause, so a claimed
    change beside it is still checked: "I've deleted the Amazon order so
    it won't count" keeps "I've deleted the Amazon order", and "Noted the
    Goa plan, and I've logged your lunch" keeps the lunch."""
    return " ".join(
        _NOTE_LINE.sub(" ", c) for c in _CLAUSE.split(reply) if c.strip() and not _ACK.search(c)
    )
