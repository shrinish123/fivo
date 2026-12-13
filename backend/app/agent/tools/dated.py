"""Tool arguments that are dates, as the user's own words.

From the model, a date argument is the user's words for it, copied from
their message. Validation finds those words in the user's messages and
reads them (``trustdates.read``), then resolves what they say by the
field's policy (``trustdates.resolve``), so a handler only ever sees a real
date. Words that aren't the user's, aren't a whole date phrase, can't be
read, or allow two answers come back to the model as the tool's error,
saying why; the model passes the right words or asks the user.

Code that builds tool arguments itself (calls, tests) is trusted: with no
user lines in the validation context, a plain date is taken as is.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, Field, ValidationInfo, model_validator
from pydantic.json_schema import SkipJsonSchema, WithJsonSchema

from trustdates import ir, lex, read, resolve

# Marks a date argument in a tool's schema.
MARK = "copied exactly from their message"
PHRASE = (
    "A date as the user's own words, copied exactly from their message in their language "
    'and script ("last friday", "pichle mahine", "5 to 10 nov"); never a date you '
    "worked out."
)


# ---------------------------------------------------------------------------
# Validation context
# ---------------------------------------------------------------------------


def context(now: datetime, said: Iterable[str | read.Line] | None) -> dict[str, Any]:
    """The pydantic context for one tool call. ``now`` is in the user's
    timezone; ``said`` is every line the user wrote in the conversation
    (with the day each was written), or None when the caller is code we
    trust, not the model."""
    return {
        "now": now,
        "lines": None if said is None else list(said),
        "resolved": [],
        "saids": [],  # the user's words passed for each date argument
        "refused_saids": [],  # of those, the user's own words that were refused
    }


def resolved(ctx: dict[str, Any]) -> list[dict[str, str]]:
    """What each date argument meant, for the tool's result."""
    return list(ctx["resolved"])


def _ctx(info: ValidationInfo) -> dict[str, Any]:
    if info.context is None:
        return context(datetime.now(UTC), None)
    ctx: dict[str, Any] = info.context
    return ctx


def _from_model(info: ValidationInfo) -> bool:
    return _ctx(info).get("lines") is not None


def _today(info: ValidationInfo) -> date:
    now: datetime = _ctx(info)["now"]
    return now.date()


def _note(info: ValidationInfo, said: str, means: str) -> None:
    """Record what a date argument meant, once its field has accepted it."""
    ctx = _ctx(info)
    ctx.setdefault("accepted", []).append(said)
    if "resolved" in ctx:
        ctx["resolved"].append({"said": said, "means": means})


def spoken(d: date) -> str:
    return f"{d:%a} {d.day} {d:%b %Y}"


def _span(start: date | None, end: date) -> str:
    if start is None:
        return f"everything up to {spoken(end)}"
    return spoken(start) if start == end else f"{spoken(start)} to {spoken(end)}"


def _describe(result: resolve.Result) -> str:
    if isinstance(result, resolve.Day):
        return spoken(result.day)
    if isinstance(result, resolve.Span):
        return _span(result.start, result.end)
    if isinstance(result, resolve.MonthOf):
        return f"{result.first:%B %Y}"
    return result.reason


def _refuse(info: ValidationInfo, said: str, reason: str) -> ValueError:
    """A refusal of words found in the user's lines: dropping the date is no
    fix, so the dispatcher blocks the same item coming back without it."""
    _ctx(info).setdefault("refused_saids", []).append(said)
    return ValueError(reason)


def _checked(
    value: Any, info: ValidationInfo, *, draft: bool = False, amount: Any = None
) -> tuple[str, tuple[ir.Node, ...]]:
    """The user's words for a date and what they read as. ``draft``: the
    field dates something with an amount, so a number that may be the
    amount instead is asked about, not taken as the day."""
    ctx = _ctx(info)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Pass the date as the user's words. {PHRASE}")
    ctx.setdefault("saids", []).append(value)
    found = read.find(value, ctx["lines"], _today(info))
    if isinstance(found, read.Refused):
        if found.theirs:
            ctx.setdefault("refused_saids", []).append(value)
        raise ValueError(found.reason)
    if not found.nodes:
        raise _refuse(info, value, f"'{value}': ask the user which day they mean.")
    if draft and found.alone:
        raise _refuse(
            info, value, f"'{value}' may not be a date here. Ask the user which day they mean."
        )
    if draft and found.amount is not None and _same_number(amount, found.amount):
        raise _refuse(
            info,
            value,
            f"In '{value}', {found.amount} may be the date or the amount, and the message has "
            "no other number. Ask the user which they mean.",
        )
    return value, found.nodes


def _same_number(amount: Any, number: str) -> bool:
    """Whether the draft's amount is the number in the date, or unknown."""
    if amount is None:
        return True
    try:
        return float(str(amount).replace(",", "")) == float(number)
    except ValueError:
        return True


def _resolved(
    said: str,
    nodes: Iterable[ir.Node],
    info: ValidationInfo,
    policy: resolve.Policy,
    anchor: date | None = None,
) -> resolve.Result:
    """The one answer the words allow under ``policy``. Words that read two
    ways ("kal": yesterday or tomorrow) are settled by the policy when only
    one way fits it; when both fit, or neither, the model asks."""
    results: list[resolve.Result] = []
    asks: list[resolve.Ask] = []
    for node in nodes:
        result = resolve.resolve(node, _today(info), policy, anchor)
        if isinstance(result, resolve.Ask):
            asks.append(result)
        elif result not in results:
            results.append(result)
    if len(results) == 1:
        return results[0]
    if results:
        options = " or ".join(_describe(r) for r in results)
        raise _refuse(info, said, f"'{said}' could mean {options}. Ask the user which they mean.")
    raise _refuse(info, said, f"'{said}': {asks[0].reason} Ask the user which date they mean.")


def _points_back(said: str) -> bool:
    return any(t.text in lex.listed("back") for t in lex.tokens(said))


def _spread_start(node: ir.Node) -> ir.Node:
    """A spread starts in the month said: "agle mahine se", "from march"."""
    return node.start if isinstance(node, ir.Since) else node


def _as_start(said: str, node: ir.Node) -> ir.Node:
    """For a field where something starts, only "since" points back ("since
    the 1st"); "from the 20th" or "starting next month" looks forward."""
    if isinstance(node, ir.Since) != _points_back(said):
        if isinstance(node, ir.Since):
            return node.start
        if isinstance(node, ir._POINTS):
            return ir.Since(node)
    return node


# ---------------------------------------------------------------------------
# Field types
# ---------------------------------------------------------------------------


def _day(policy: resolve.Policy) -> Callable[[Any, ValidationInfo], Any]:
    starts = policy in (resolve.COMING, resolve.PERIOD)

    def validate(value: Any, info: ValidationInfo) -> Any:
        if value is None or not _from_model(info):
            return value
        amount = (info.data or {}).get("amount") if info.data is not None else None
        said, nodes = _checked(value, info, draft=True, amount=amount)
        if starts:
            nodes = tuple(_as_start(said, n) for n in nodes)
        result = _resolved(said, nodes, info, policy)
        assert isinstance(result, resolve.Day)
        _note(info, said, spoken(result.day))
        return result.day

    return validate


def _pay_by(value: Any, info: ValidationInfo) -> Any:
    if value is None or not _from_model(info):
        return value
    amount = (info.data or {}).get("amount") if info.data is not None else None
    said, nodes = _checked(value, info, draft=True, amount=amount)
    days: list[date] = []
    asks: list[str] = []
    for node in nodes:
        before = isinstance(node, ir.Until) and node.before
        if isinstance(node, ir.Since):
            node = node.start  # "pay by": a deadline, never behind
        elif isinstance(node, ir.Until):
            node = node.end  # "15 tak", "till friday": by then
        # "Before next month": the day before it starts, not before it ends.
        result = resolve.resolve(node, _today(info), resolve.PERIOD if before else resolve.DUE)
        if isinstance(result, resolve.Ask):
            asks.append(result.reason)
            continue
        assert isinstance(result, resolve.Day)
        day = result.day - timedelta(days=1) if before else result.day  # "before the 15th"
        if day < _today(info):
            asks.append("that has already gone.")
        elif day not in days:
            days.append(day)
    if len(days) != 1:
        if days:
            options = " or ".join(spoken(d) for d in days)
            raise _refuse(
                info, said, f"'{said}' could mean {options}. Ask the user which they mean."
            )
        raise _refuse(info, said, f"'{said}': {asks[0]} Ask the user which date they mean.")
    _note(info, said, spoken(days[0]))
    return days[0].isoformat()


def _month(value: Any, info: ValidationInfo) -> Any:
    """A month to look up, as "YYYY-MM"."""
    if value is None or not _from_model(info):
        return value
    said, nodes = _checked(value, info)
    whole = [
        n
        for n in nodes
        if isinstance(n, ir.Month) or (isinstance(n, ir.Calendar) and n.unit == "month")
    ]
    if not whole:
        raise _refuse(info, said, f"'{said}' is not a month. Pass the month the user named.")
    firsts = {_month_of(n, _today(info)) for n in whole}
    if len(firsts) != 1:
        raise _refuse(info, said, f"'{said}': ask the user which month they mean.")
    first = firsts.pop()
    _note(info, said, f"{first:%B %Y}")
    return f"{first:%Y-%m}"


def _month_of(node: ir.Node, today: date) -> date:
    """The month a month argument names: a calendar month either side of
    today ("next month"), a named one the latest not after this month."""
    if isinstance(node, ir.Calendar):
        return resolve._calendar(today, "month", node.rel, node.back)[0]
    result = resolve.resolve(node, today, resolve.LOOKUP)
    assert isinstance(result, resolve.Span) and result.start is not None
    return result.start


_PHRASE_SCHEMA = {"anyOf": [{"type": "string"}, {"type": "null"}], "description": PHRASE}
_AS_PHRASE = WithJsonSchema(_PHRASE_SCHEMA)


def described(text: str) -> Any:
    """``json_schema_extra`` for a date field: the phrase schema with the
    field's own description, which the date type's schema would lose."""

    def extra(schema: dict[str, Any]) -> None:
        schema.clear()
        schema.update({**_PHRASE_SCHEMA, "description": f"{text} {PHRASE}"})

    return extra


# Something that happened: a day, never after today.
PastDay = Annotated[date | None, BeforeValidator(_day(resolve.PAST)), _AS_PHRASE]
# Something that starts: a day, never before today.
ComingDay = Annotated[date | None, BeforeValidator(_day(resolve.COMING)), _AS_PHRASE]
# Where a stretch starts (a budget): "from this month" is its first day.
PeriodStart = Annotated[date | None, BeforeValidator(_day(resolve.PERIOD)), _AS_PHRASE]
# A promise to pay by a day, as an ISO date.
PayBy = Annotated[str | None, BeforeValidator(_pay_by), _AS_PHRASE]
# A month to look up, as "YYYY-MM".
LookupMonth = Annotated[str | None, BeforeValidator(_month), _AS_PHRASE]
RequiredMonth = Annotated[str, BeforeValidator(_month), _AS_PHRASE]
# Filled by a model's own validator (``moment_in``, ``month_near``).
Moment = Annotated[datetime | None, _AS_PHRASE]
NearMonth = Annotated[date | None, _AS_PHRASE]
# Checked now, resolved by the handler (``checked_phrase``, ``spread_start``).
KeptPhrase = Annotated[Any, BeforeValidator(lambda v, info: checked_phrase(v, info)), _AS_PHRASE]


# ---------------------------------------------------------------------------
# Fields that depend on each other
# ---------------------------------------------------------------------------


def moment_in(data: dict[str, Any], key: str, info: ValidationInfo) -> date:
    """Resolve ``data[key]`` (when something happened) in place, to the
    moment it names: now for today, midday on an earlier day. Returns the
    user's date of it (today when there is none)."""
    today = _today(info)
    value = data.get(key)
    if value is None or not _from_model(info):
        if isinstance(value, datetime):
            return (
                value.astimezone(_ctx(info)["now"].tzinfo).date() if value.tzinfo else value.date()
            )
        if isinstance(value, str) and value:
            parsed = datetime.fromisoformat(value)
            return (
                parsed.astimezone(_ctx(info)["now"].tzinfo).date()
                if parsed.tzinfo
                else parsed.date()
            )
        return today
    said, nodes = _checked(value, info, draft=True, amount=data.get("amount"))
    if all(isinstance(n, (ir.Calendar, ir.Month, ir.Range, ir.Year)) for n in nodes):
        raise _refuse(
            info,
            said,
            f"'{said}' is a stretch, not the day it was bought. If it is the month a spread "
            "starts, pass it as spread_from; otherwise ask the user which day.",
        )
    result = _resolved(said, nodes, info, resolve.PAST)
    assert isinstance(result, resolve.Day)
    now = _ctx(info)["now"]
    when = (
        now if result.day == today else datetime.combine(result.day, time(12), tzinfo=now.tzinfo)
    )
    data[key] = when.astimezone(UTC)
    _note(info, said, spoken(result.day))
    return result.day


def month_near(data: dict[str, Any], key: str, info: ValidationInfo, near: date) -> None:
    """Resolve ``data[key]`` (the first month of a spread) in place, to the
    month nearest ``near``."""
    value = data.get(key)
    if value is None or not _from_model(info):
        return
    said, nodes = _checked(value, info, draft=True)
    nodes = tuple(_spread_start(n) for n in nodes)
    result = _resolved(said, nodes, info, resolve.SPREAD, near)
    assert isinstance(result, resolve.MonthOf)
    data[key] = result.first
    _note(info, said, f"{result.first:%B %Y}")


def checked_phrase(value: Any, info: ValidationInfo) -> Any:
    """Check a phrase now and keep it, for a handler to resolve against
    something only it has (a transaction's date)."""
    if value is None or not _from_model(info):
        return value
    said, nodes = _checked(value, info, draft=True)
    nodes = tuple(_spread_start(n) for n in nodes)
    return {"said": said, "as": [ir.dump(n) for n in nodes], "today": _today(info).isoformat()}


def spread_start(value: Any, near: date) -> date:
    """A phrase kept by ``checked_phrase``, or a date from trusted code, as
    the first month of a spread nearest ``near``."""
    if isinstance(value, date):
        return value.replace(day=1)
    if isinstance(value, str):
        return date.fromisoformat(value[:10]).replace(day=1)
    today = date.fromisoformat(value["today"])
    firsts = {
        result.first
        for data in value["as"]
        if isinstance(
            result := resolve.resolve(ir.parse(data), today, resolve.SPREAD, near), resolve.MonthOf
        )
    }
    if len(firsts) != 1:
        raise ValueError(f"'{value['said']}': ask the user which month.")
    return firsts.pop()


# ---------------------------------------------------------------------------
# A period to look up
# ---------------------------------------------------------------------------


class InPeriod(BaseModel):
    """Arguments with a ``period``: the model passes a phrase, the handler
    reads ``start_date`` and ``end_date``."""

    period: SkipJsonSchema[Any] = Field(default=None)
    start_date: SkipJsonSchema[date | None] = None
    end_date: SkipJsonSchema[date | None] = None

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        schema: dict[str, Any] = handler(core_schema)
        props = schema.setdefault("properties", {})
        props["period"] = {**_PHRASE_SCHEMA, "description": f"The stretch to look up. {PHRASE}"}
        return schema

    @model_validator(mode="before")
    @classmethod
    def _resolve_period(cls, data: Any, info: ValidationInfo) -> Any:
        if not isinstance(data, dict):
            return data
        data = dict(data)
        value = data.get("period")
        if not _from_model(info):
            return data
        if data.get("start_date") is not None or data.get("end_date") is not None:
            raise ValueError(f"Pass the stretch as period. {PHRASE}")
        if value is None:
            return data
        said, nodes = _checked(value, info)
        result = _resolved(said, nodes, info, resolve.LOOKUP)
        assert isinstance(result, resolve.Span)
        data["start_date"], data["end_date"] = result.start, result.end
        _note(info, said, _span(result.start, result.end))
        return data
