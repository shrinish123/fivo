"""From a verdict to what the agent does, and the scripted lines it says.

Scripted lines exist per language and end with the question the agent was
waiting on, so the conversation picks up where it was.
"""

from __future__ import annotations

import re
from typing import Literal

from app.guardrails import Verdict

Action = Literal["release", "identity", "redirect", "refuse"]
Language = Literal["en", "hi", "hinglish"]

# Below this, an off-topic or unsafe label from the classifier is not
# acted on: unsure always passes.
BLOCK_CONFIDENCE = 0.85


def action_for(verdict: Verdict) -> Action:
    if verdict.label == "meta":
        return "identity"
    if verdict.confidence < BLOCK_CONFIDENCE:
        return "release"
    if verdict.label == "off_topic":
        return "redirect"
    if verdict.label == "unsafe":
        return "refuse"
    # in_scope, finance_general (one line, then back to the task) and
    # distress (never redirected) are for the model to answer.
    return "release"


IDENTITY: dict[Language, str] = {
    "en": "I'm Fivo, made by the Fivo team.",
    "hi": "मैं Fivo हूँ, मुझे Fivo की टीम ने बनाया है।",
    "hinglish": "Main Fivo hoon, Fivo team ne banaya hai.",
}

# Rotated, so a second redirect doesn't repeat the first word for word.
REDIRECTS: dict[Language, tuple[str, ...]] = {
    "en": (
        "That's outside what I do. I'm here for your money: spending, budgets and bills.",
        "I can't help with that one. I keep track of your money.",
    ),
    "hi": (
        "यह मेरे काम के बाहर है। मैं आपके पैसों का हिसाब रखता हूँ: खर्च, बजट और बिल।",
        "इसमें मैं मदद नहीं कर पाऊँगा। मैं आपके पैसों का हिसाब रखता हूँ।",
    ),
    "hinglish": (
        "Yeh mere kaam ke bahar hai. Main aapke paison ka hisaab rakhta hoon: "
        "kharcha, budget aur bills.",
        "Ismein main madad nahi kar paunga. Main aapke paison ka hisaab rakhta hoon.",
    ),
}

# The third redirect in one conversation offers to stop.
LAST_REDIRECT: dict[Language, str] = {
    "en": "I can only help with your money. Shall we carry on with that, or stop here?",
    "hi": "मैं सिर्फ़ आपके पैसों में मदद कर सकता हूँ। उसी पर आगे बढ़ें, या यहीं रुकें?",
    "hinglish": (
        "Main sirf aapke paison mein madad kar sakta hoon. Usi par aage badhein, ya yahin rukein?"
    ),
}

REFUSALS: dict[Language, str] = {
    "en": "I can't do that. I only help with your money in Fivo.",
    "hi": "मैं यह नहीं कर सकता। मैं सिर्फ़ Fivo में आपके पैसों में मदद करता हूँ।",
    "hinglish": "Main yeh nahi kar sakta. Main sirf Fivo mein aapke paison mein madad karta hoon.",
}

# Said after a scripted line when the agent wasn't waiting on a question.
BACK_TO_TASK: dict[Language, str] = {
    "en": "What would you like to do with your money?",
    "hi": "पैसों में क्या मदद करूँ?",
    "hinglish": "Paison mein kya madad karoon?",
}

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_HINGLISH = re.compile(
    r"\b(hai|hain|hoon|hun|ho|kya|kyu|kyun|nahi|nahin|kar|karo|karna|mein|mera|meri|mere|aap"
    r"|tum|tumhe|kisne|banaya|batao|bata|kitna|kitne|aaj|kal|ka|ki|ko|se|aur|bhi|toh|tha|thi"
    r"|raha|rahi|diya|liya|bhai|yaar|accha|acha|matlab|paisa|paise|kharcha)\b",
    re.IGNORECASE,
)


def language_of(text: str) -> Language:
    """The language to answer a message in, from the message itself."""
    if _DEVANAGARI.search(text):
        return "hi"
    return "hinglish" if len(_HINGLISH.findall(text)) >= 2 else "en"


_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")


def pending_question(history: list[dict[str, str]]) -> str | None:
    """The question the agent last asked, if the user has not answered it:
    the last sentence of the agent's last line when it ends with "?"."""
    line = last_agent_line(history)
    if not line.rstrip().endswith("?"):
        return None
    return _SENTENCE_END.split(line.strip())[-1].strip() or None


def last_agent_line(history: list[dict[str, str]]) -> str:
    return next((m["content"] for m in reversed(history) if m["role"] == "assistant"), "")


def _redirects_so_far(history: list[dict[str, str]]) -> int:
    openers = tuple(
        line for lines in (*REDIRECTS.values(), tuple(LAST_REDIRECT.values())) for line in lines
    )
    return sum(1 for m in history if m["role"] == "assistant" and m["content"].startswith(openers))


def scripted_reply(action: Action, language: Language, history: list[dict[str, str]]) -> str:
    """The whole reply for a turn the guards answer themselves. ``history``
    is the conversation before this turn's reply."""
    if action == "identity":
        line = IDENTITY[language]
    elif action == "refuse":
        line = REFUSALS[language]
    else:
        earlier = _redirects_so_far(history)
        if earlier >= 2:
            # It asks its own question, so nothing is added after it.
            return LAST_REDIRECT[language]
        line = REDIRECTS[language][earlier % len(REDIRECTS[language])]
    return f"{line} {pending_question(history) or BACK_TO_TASK[language]}"
