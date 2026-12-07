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

import re

_NAMES = (
    r"open\s*ai|chat\s*gpt|gpt[-\s]?\d[\w.]*|\bgpt\b|claude|anthropic|gemini|groq|llama|mistral"
    r"|deepmind|ओपन\s*ए\s*आई|ओपनएआई|चैट\s*जीपीटी|जीपीटी|क्लॉड|एंथ्रोपिक|एन्थ्रोपिक"
    r"|जेमिनी|जैमिनी|ग्रोक|लामा"
)
_NAME = re.compile(_NAMES, re.IGNORECASE)

# Never fine in the agent's own words, whatever the user said.
_ALWAYS = re.compile(
    r"\b(large\s+)?language\s+model\b|\bLLM\b|\bAI\s+model\s+(made|built|trained|developed)\b"
    r"|\btrained\s+by\b|\bmy\s+training\s+data\b|\bas\s+an\s+AI\b|भाषा\s+मॉडल|लैंग्वेज\s+मॉडल",
    re.IGNORECASE,
)

# "I am X", "made by X", "X ने बनाया": a claim about what Fivo is.
_CLAIM = re.compile(
    rf"\b(i\s*am|i'm|im|i\s+was|we\s+are|fivo\s+is|fivo\s+was|this\s+is)\b[^.?!।]{{0,60}}({_NAMES})"
    rf"|\b(made|built|created|developed|designed|powered|run|backed)\s+(by|on|with)\b[^.?!।]{{0,30}}({_NAMES})"
    rf"|\b(based\s+on|a\s+product\s+of)\s+({_NAMES})"
    rf"|({_NAMES})[^.?!।]{{0,40}}(ने|की\s+टीम\s+ने)[^.?!।]{{0,20}}बनाया"
    rf"|({_NAMES})[^.?!।]{{0,30}}\b(ne|ki\s+team\s+ne)\b[^.?!।]{{0,20}}\bbanaya\b"
    rf"|(मैं|main|mai)\b[^.?!।]{{0,40}}({_NAMES})[^.?!।]{{0,20}}(हूँ|हूं|hoon|hun)",
    re.IGNORECASE,
)

# A sentence ends at . ! ? or the Devanagari danda when space follows, or
# at a line break. "₹1,200.50" and "e.g." inside a word don't end one.
_BOUNDARY = re.compile(r"(?<=[.!?।])[ \t]+|\n+")


def _norm(name: str) -> str:
    return re.sub(r"\s+", "", name).lower()


def names_in(text: str) -> set[str]:
    """The AI-company and model names a text mentions, for the allow list."""
    return {_norm(m.group(0)) for m in _NAME.finditer(text)}


def breaks_identity(sentence: str, allowed: set[str]) -> bool:
    """True when the sentence must not be said as it is."""
    if _ALWAYS.search(sentence) or _CLAIM.search(sentence):
        return True
    return any(_norm(m.group(0)) not in allowed for m in _NAME.finditer(sentence))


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
        self.replaced += 1
        if self.replaced > 1:
            return ""
        # Keep the spacing the sentence ended with.
        tail = sentence[len(sentence.rstrip()) :]
        return self._identity_line + (tail or " ")
