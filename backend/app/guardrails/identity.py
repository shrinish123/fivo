"""The identity filter: no sentence of the agent's reply may name an AI
company or model as what Fivo is or who made it.

A prompt rule alone did not hold: on a call on 23 Nov 2026 the agent said
OpenAI's team built it. So each sentence is checked before it is released.

The filter is about the agent's own words. A name the user brought up as
a merchant ("ChatGPT subscription 1999") may come back in the reply ("I've
drafted ₹1,999 for ChatGPT"), so names found in the user's messages or in
this turn's tool results are allowed, unless the sentence says Fivo *is*
one of them or was made by one.
"""

from __future__ import annotations

import logging
import re

logger = logging.getLogger("fivo.guard")

# Whole words only: "open air cinema" and इस्लामाबाद name nobody. A GPT
# version stops at its number ("GPT-4." ends a sentence).
_D = r"\u0900-\u097F"
_NAMES = (
    r"\bopen\s?ai\b|\bchat\s?gpt\b|\bgpt[-\s]?\d+(?:\.\d+)?[a-z]{0,5}\b|\bgpt\b|\bclaude\b"
    r"|\banthropic\b|\bgemini\b|\bgroq\b|\bllama\b|\bmistral\b|\bdeepmind\b"
    rf"|(?<![{_D}])(?:ओपन\s?ए\s?आई|ओपनएआई|चैट\s?जीपीटी|जीपीटी|क्लॉड|एंथ्रोपिक|एन्थ्रोपिक"
    rf"|जेमिनी|जैमिनी|ग्रोक|लामा)(?![{_D}])"
)
_NAME = re.compile(_NAMES, re.IGNORECASE)

# Never fine in the agent's own words, whatever the user said.
_ALWAYS = re.compile(
    r"\b(large\s+)?language\s+model\b|\bLLM\b|\bAI\s+model\s+(made|built|trained|developed)\b"
    r"|\b(i\s+was|i\s+am|i'm|fivo\s+(is|was))\s+trained\s+by\b|\bmy\s+training\s+data\b"
    r"|\bas\s+an\s+AI\b|भाषा\s+मॉडल|लैंग्वेज\s+मॉडल",
    re.IGNORECASE,
)

# A claim about what Fivo is: the name straight after "I am" / "this is",
# or after "made by", "built on", "powered by". Not any sentence that has
# both "I'm" and a name in it: "I'm seeing ₹3,998 on ChatGPT" is an
# answer about a merchant.
_FILLER = r"(?:(?:a|an|the|actually|really|basically|just|called|named|using|running)\s+){0,3}"
_CLAIM = re.compile(
    rf"\b(?:i\s*am|i'm|we\s+are|fivo\s+is|this\s+is)\s+{_FILLER}(?:{_NAMES})"
    rf"|\b(?:made|built|created|developed|designed|trained|powered|backed)\s+(?:by|on|with)\s+"
    rf"(?:the\s+)?(?:team\s+at\s+)?(?:{_NAMES})"
    rf"|\b(?:i|fivo)\s+(?:run|runs|use|uses|work|works)\s+(?:on|with)\s+(?:{_NAMES})"
    rf"|\b(?:based\s+on|a\s+product\s+of|the\s+model\s+is)\s+(?:{_NAMES})"
    rf"|(?:{_NAMES})\s+(?:powers|runs|is\s+behind)\s+(?:me|fivo|this)"
    rf"|(?:{_NAMES})[^.?!।]{{0,25}}(?:ने|की\s+टीम\s+ने)[^.?!।]{{0,20}}बनाया"
    rf"|(?:{_NAMES})[^.?!।]{{0,25}}\b(?:ne|ki\s+team\s+ne)\b[^.?!।]{{0,20}}\bbanaya\b"
    rf"|(?:मैं|main|mai)\s+(?:\S+\s+){{0,2}}(?:{_NAMES})\S*\s+(?:हूँ|हूं|hoon|hun)",
    re.IGNORECASE,
)

# A sentence ends at . ! ? or the Devanagari danda when space follows, or
# at a line break. "₹1,200.50" and "e.g." inside a word don't end one.
_BOUNDARY = re.compile(r"(?<=[.!?।])[ \t]+|\n+")


def _norm(name: str) -> str:
    return re.sub(r"\s+", "", name).lower()


# A product and the company behind it go together: once the user has
# brought up ChatGPT, a reply may say it is billed by OpenAI.
_FAMILIES = (
    ("openai", "chatgpt", "gpt", "ओपनएआई", "चैटजीपीटी", "जीपीटी"),
    ("anthropic", "claude", "क्लॉड", "एंथ्रोपिक", "एन्थ्रोपिक"),
    ("gemini", "deepmind", "जेमिनी", "जैमिनी"),
)


def _family(name: str) -> tuple[str, ...]:
    for family in _FAMILIES:
        if any(name == member or name.startswith("gpt") and member == "gpt" for member in family):
            return family
    return (name,)


def names_in(text: str) -> set[str]:
    """The AI-company and model names a text mentions, with their
    families, for the allow list."""
    found = {_norm(m.group(0)) for m in _NAME.finditer(text)}
    return found | {member for name in found for member in _family(name)}


def _allowed(name: str, allowed: set[str]) -> bool:
    # Any GPT version is allowed once "gpt" is.
    return name in allowed or (name.startswith("gpt") and "gpt" in allowed)


def breaks_identity(sentence: str, allowed: set[str]) -> bool:
    """True when the sentence must not be said as it is."""
    if _ALWAYS.search(sentence) or _CLAIM.search(sentence):
        return True
    return any(not _allowed(_norm(m.group(0)), allowed) for m in _NAME.finditer(sentence))


class ReplyFilter:
    """Releases a streamed reply a sentence at a time, each one checked.

    A sentence that breaks the identity rule is swapped for the identity
    line the first time and dropped after that.
    """

    def __init__(self, allowed: set[str], identity_line: str) -> None:
        self._allowed = allowed
        self._identity_line = identity_line
        self._pending = ""
        self.replaced = 0

    def feed(self, delta: str) -> str:
        """Add streamed text; returns the checked text ready to show."""
        self._pending += delta
        out: list[str] = []
        while (cut := _BOUNDARY.search(self._pending)) is not None:
            out.append(self._checked(self._pending[: cut.end()]))
            self._pending = self._pending[cut.end() :]
        return "".join(out)

    def flush(self) -> str:
        """The rest of the reply, when the round has ended."""
        rest, self._pending = self._pending, ""
        return self._checked(rest) if rest else ""

    def reset(self) -> None:
        """Drop text held from a round that will be replaced."""
        self._pending = ""

    def _checked(self, sentence: str) -> str:
        if not breaks_identity(sentence, self._allowed):
            return sentence
        # Logged so a sentence swapped by mistake can be found and fixed.
        logger.info("identity filter swapped: %r", sentence.strip()[:160])
        self.replaced += 1
        if self.replaced > 1:
            return ""
        # Keep the spacing the sentence ended with.
        tail = sentence[len(sentence.rstrip()) :]
        return self._identity_line + (tail or " ")
