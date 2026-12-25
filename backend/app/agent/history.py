"""What the chat model sees of the conversation before this turn (D4 on
the design board).

The last few turns go in whole, as the tool calls and results the model
made and read, so a follow-up can use a figure a tool returned instead of
the model's own wording of it. Older turns keep their tool calls but not
the results: a line says the lookup ran and that the tool can be called
again, since its figures may have changed. Oldest turns drop out once the
history passes its budget.

Rows come in OpenAI chat format (the gateway's), oldest first.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

# Turns before this one that go in whole.
FULL_TURNS = 3
# A tool result longer than this (as JSON) is cut down to fit: room for
# a default page of transactions (20 rows), so "the third one" still works.
RESULT_CHARS = 4000
# Rough tokens for the whole history; oldest turns drop out past it.
BUDGET_TOKENS = 8000
# Messages read from the database for one turn.
LOAD_MESSAGES = 80

# Stands in for the result of a tool call in an older turn. It says the
# lookup was real: a bare "not kept" reads to the model as if its earlier
# answer had no source.
EARLIER_RESULT = json.dumps(
    {
        "earlier_result": (
            "This lookup ran and its result was shown at the time; it is left out "
            "here to save space. The reply after it was based on it. Call the tool "
            "again if you need the figures now."
        )
    }
)

# Added to an earlier draft's result: the draft may have been saved or
# dropped since, and the prompt's list of drafts says which.
DRAFT_NOTE = "Drafted then; whether it was saved since is in DRAFTS SO FAR."


class Row(Protocol):
    role: str
    content: str
    tool_uses: list[dict[str, Any]] | None
    tool_results: list[dict[str, Any]] | None


@dataclass
class _Turn:
    rows: list[Row]


def messages(rows: Sequence[Row]) -> list[dict[str, Any]]:
    """The model's view of ``rows``, the conversation oldest first. When the
    last row is this turn's user message it is kept, last, as it is."""
    current = rows[-1] if rows and rows[-1].role == "user" else None
    earlier = list(rows[:-1] if current is not None else rows)
    turns = _turns(earlier)
    # The window can open part-way through a turn; a reply or tool call
    # with no message before it is not a turn a provider takes.
    while turns and turns[0].rows[0].role != "user":
        turns.pop(0)
    rendered = [_render(t, n, whole=n >= len(turns) - FULL_TURNS) for n, t in enumerate(turns)]
    # Oldest turns go first; the last one stays whatever its size.
    while len(rendered) > 1 and _tokens(rendered) > BUDGET_TOKENS:
        rendered.pop(0)
    out = [m for turn in rendered for m in turn]
    if current is not None:
        out.append({"role": "user", "content": current.content})
    return out


def texts(history: Sequence[dict[str, Any]]) -> list[str]:
    """What was said in ``history``: user and assistant lines, without tool
    calls and results (for routing and date reading, which go by words)."""
    return [
        m["content"]
        for m in history
        if m.get("role") in ("user", "assistant") and not m.get("tool_calls") and m.get("content")
    ]


def _turns(rows: list[Row]) -> list[_Turn]:
    """A turn starts at a user message. Replies before the first one (none
    in practice) make a turn of their own."""
    turns: list[_Turn] = []
    for r in rows:
        if r.role == "user" or not turns:
            turns.append(_Turn([r]))
        else:
            turns[-1].rows.append(r)
    return turns


def _render(turn: _Turn, n: int, *, whole: bool) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in turn.rows:
        if r.role == "user":
            out.append({"role": "user", "content": r.content})
            continue
        # Calls and results are stored side by side, in step; a provider
        # may reuse an id within a turn, so they pair up by place.
        uses_ = list(r.tool_uses or [])
        results_ = list(r.tool_results or [])
        rounds: dict[int, list[tuple[int, dict[str, Any], Any]]] = {}
        for k, use in enumerate(uses_):
            if isinstance(use, dict) and use.get("name"):
                res = results_[k] if k < len(results_) else None
                result = res.get("result") if isinstance(res, dict) else None
                rounds.setdefault(int(use.get("round") or 0), []).append((k, use, result))
        for _, calls in sorted(rounds.items()):
            uses = [u for _, u, _ in calls]
            ids = [f"h{n}_{k}" for k, _, _ in calls]
            out.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": i,
                            "type": "function",
                            "function": {
                                "name": u["name"],
                                "arguments": json.dumps(u.get("args") or {}, ensure_ascii=False),
                            },
                        }
                        for i, u in zip(ids, uses, strict=True)
                    ],
                }
            )
            for i, (_, _, result) in zip(ids, calls, strict=True):
                if not whole:
                    content = EARLIER_RESULT
                elif result is None:
                    content = json.dumps(
                        {"ok": False, "error": "No result was kept for this call."}
                    )
                else:
                    # One draft has a top-level proposal_id; a bulk one, proposals.
                    if isinstance(result, dict) and (
                        result.get("proposals") or result.get("proposal_id")
                    ):
                        result = {**result, "note": DRAFT_NOTE}
                    content = trim(result)
                out.append({"role": "tool", "tool_call_id": i, "content": content})
        out.append({"role": "assistant", "content": r.content})
    return out


def trim(result: Any, limit: int = RESULT_CHARS) -> str:
    """``result`` as compact JSON of at most about ``limit`` characters.
    Long lists are shortened first, with a count of what was left out;
    what still doesn't fit is cut as text."""
    data = json.loads(json.dumps(result, default=str))
    s = _dump(data)
    while len(s) > limit and _shorten_longest_list(data):
        s = _dump(data)
    if len(s) <= limit:
        return s
    # Cut as text. Quoting the cut text makes it longer, so cut until the
    # whole thing fits.
    keep = limit
    while True:
        out = _dump({"partial": s[: max(keep, 0)], "note": "cut short to save space"})
        if len(out) <= limit or keep <= 0:
            return out
        keep -= max(len(out) - limit, 16)


def _dump(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _shorten_longest_list(data: Any) -> bool:
    """Halve the longest list held under a dict key, noting how many items
    it lost in ``<key>_left_out``. False when no list has two items."""
    best: tuple[int, dict[str, Any], str] | None = None
    stack = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(v, list) and len(v) > 1 and (best is None or len(v) > best[0]):
                    best = (len(v), node, k)
                if isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(node, list):
            stack.extend(x for x in node if isinstance(x, (dict, list)))
    if best is None:
        return False
    size, parent, key = best
    keep = size // 2
    parent[key] = parent[key][:keep]
    more = f"{key}_left_out"
    parent[more] = int(parent.get(more) or 0) + (size - keep)
    return True


def _tokens(turns: list[list[dict[str, Any]]]) -> int:
    """Rough tokens, on the high side: about 3 characters each for ASCII
    (tool JSON with ids runs short of 4) and one each for other scripts
    (Devanagari, Tamil)."""
    total = 0
    for t in turns:
        for m in t:
            s = json.dumps(m, ensure_ascii=False)
            wide = sum(1 for ch in s if ord(ch) > 127)
            total += (len(s) - wide) // 3 + wide
    return total
