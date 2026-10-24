"""The part of the call agent's prompt that changes per call: its goal and
call flow. The Bolna agent's system prompt (bolna/prompt_*.md) holds
`{call_brief}`, filled from the call's user_data, so one agent runs both
the daily check-in and the weekly review.

Briefs are markdown in ./briefs, `<kind>_<language>.md`; the daily ones are
the prompts' original Goal and Call flow sections.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

BRIEFS = Path(__file__).parent / "briefs"


@cache
def brief(kind: str, language: str) -> str:
    """The brief for a call kind (daily / review), falling back to English."""
    path = BRIEFS / f"{kind}_{language}.md"
    if not path.exists():
        path = BRIEFS / f"{kind}_en.md"
    return path.read_text()
