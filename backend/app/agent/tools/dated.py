"""Tool arguments that are dates, as checked phrases.

From the model, a date argument is a phrase: the user's own words copied
(``said``) and the structure it read from them (``as``, see
``trustdates.ir``). Validation checks the structure against the user's
messages (``trustdates.check``) and resolves it by the field's policy
(``trustdates.resolve``), so a handler only ever sees a real date. A phrase
that fails the check comes back to the model as the tool's error, saying
what is wrong; the model fixes it or asks the user.

Code that builds tool arguments itself (calls, tests) is trusted: with no
user lines in the validation context, a plain date is taken as is.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, time
from typing import Annotated, Any, cast

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationInfo, model_validator
from pydantic.json_schema import SkipJsonSchema, WithJsonSchema

from trustdates import check, ir, lex, resolve

PHRASE = (
    "A date in the user's words: {said: their words for it, copied exactly from their "
    "message, in their language and script; as: its structure (see DATES)}."
)


class Phrase(BaseModel):
    """What the model passes for a date."""

    model_config = ConfigDict(populate_by_name=True)

    said: str = Field(description="The user's words for the date, copied exactly.")
    as_: dict[str, Any] = Field(alias="as", description="Its structure (see DATES).")


# ---------------------------------------------------------------------------
# Validation context
# ---------------------------------------------------------------------------


def context(now: datetime, said: Iterable[str] | None) -> dict[str, Any]:
    """The pydantic context for one tool call. ``now`` is in the user's
    timezone; ``said`` is every line the user wrote in the conversation,
    or None when the caller is code we trust, not the model."""
    return {"now": now, "lines": None if said is None else list(said), "resolved": []}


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
    ctx = _ctx(info)
    if "resolved" in ctx:
        ctx["resolved"].append({"said": said, "means": means})


def spoken(d: date) -> str:
    return f"{d:%a} {d.day} {d:%b %Y}"


def _span(start: date | None, end: date) -> str:
    if start is None:
        return f"everything up to {spoken(end)}"
    return spoken(start) if start == end else f"{spoken(start)} to {spoken(end)}"


class _Refused(ValueError):
    pass


def _checked(value: Any, info: ValidationInfo, *, start: bool = False) -> tuple[str, ir.Node]:
    """The phrase's words and structure, once the check passes."""
    if not isinstance(value, dict):
        raise ValueError(f"Pass the date as {{said, as}}, not {type(value).__name__}. {PHRASE}")
    phrase = Phrase.model_validate(value)
    try:
        node = ir.parse(phrase.as_)
    except ir.InvalidStructureError as exc:
        raise ValueError(f"'as' for '{phrase.said}': {exc}") from None
    verdict = check.check(phrase.said, node, _ctx(info)["lines"], start=start)
    if not verdict:
        raise ValueError(
            " ".join(verdict.reasons) + " If the words really say something else, ask the user."
        )
    return phrase.said, node


def _resolved(
    said: str,
    node: ir.Node,
    info: ValidationInfo,
    policy: resolve.Policy,
    anchor: date | None = None,
) -> resolve.Result:
    result = resolve.resolve(node, _today(info), policy, anchor)
    if isinstance(result, resolve.Ask):
        raise ValueError(f"'{said}': {result.reason} Ask the user which date they mean.")
    return result


def _points_back(said: str) -> bool:
    return any(t.text in lex.listed("back") for t in lex.tokens(said))


# ---------------------------------------------------------------------------
# Field types
# ---------------------------------------------------------------------------


def _day(policy: resolve.Policy) -> Callable[[Any, ValidationInfo], Any]:
    starts = policy in (resolve.COMING, resolve.PERIOD)

    def validate(value: Any, info: ValidationInfo) -> Any:
        if value is None or not _from_model(info):
            return value
        said, node = _checked(value, info, start=starts)
        if starts and isinstance(node, ir.Since) != _points_back(said):
            # Only "since" points a start back ("since the 1st"); "from the
            # 20th" or "starting next month" looks forward.
            node = (
                node.start if isinstance(node, ir.Since) else ir.Since(start=cast(ir.Point, node))
            )
        result = _resolved(said, node, info, policy)
        assert isinstance(result, resolve.Day)
        _note(info, said, spoken(result.day))
        return result.day

    return validate


def _pay_by(value: Any, info: ValidationInfo) -> Any:
    if value is None or not _from_model(info):
        return value
    said, node = _checked(value, info, start=True)
    if isinstance(node, ir.Since):
        node = node.start  # "pay by": a deadline, never behind
    result = _resolved(said, node, info, resolve.DUE)
    assert isinstance(result, resolve.Day)
    _note(info, said, spoken(result.day))
    return result.day.isoformat()


def _month(value: Any, info: ValidationInfo) -> Any:
    """A month to look up, as "YYYY-MM"."""
    if value is None or not _from_model(info):
        return value
    said, node = _checked(value, info)
    result = _resolved(said, node, info, resolve.LOOKUP)
    assert isinstance(result, resolve.Span) and result.start is not None
    if (result.start.year, result.start.month) != (
        result.end.year,
        result.end.month,
    ) or result.start.day != 1:
        raise ValueError(
            f"'{said}' is not one month ({_span(result.start, result.end)}). Pass a month."
        )
    _note(info, said, f"{result.start:%B %Y}")
    return f"{result.start:%Y-%m}"


_PHRASE_OBJECT = {
    "type": "object",
    "properties": {
        "said": {
            "type": "string",
            "description": "The user's words for the date, copied exactly.",
        },
        "as": {"type": "object", "description": "Its structure (see DATES)."},
    },
    "required": ["said", "as"],
}
_PHRASE_SCHEMA = {"anyOf": [_PHRASE_OBJECT, {"type": "null"}]}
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
    said, node = _checked(value, info)
    result = _resolved(said, node, info, resolve.PAST)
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
    said, node = _checked(value, info, start=True)
    result = _resolved(said, node, info, resolve.SPREAD, near)
    assert isinstance(result, resolve.MonthOf)
    data[key] = result.first
    _note(info, said, f"{result.first:%B %Y}")


def checked_phrase(value: Any, info: ValidationInfo) -> Any:
    """Check a phrase now and keep it, for a handler to resolve against
    something only it has (a transaction's date)."""
    if value is None or not _from_model(info):
        return value
    said, node = _checked(value, info, start=True)
    return {"said": said, "as": ir.dump(node), "today": _today(info).isoformat()}


def spread_start(value: Any, near: date) -> date:
    """A phrase kept by ``checked_phrase``, or a date from trusted code, as
    the first month of a spread nearest ``near``."""
    if isinstance(value, date):
        return value.replace(day=1)
    if isinstance(value, str):
        return date.fromisoformat(value[:10]).replace(day=1)
    result = resolve.resolve(
        ir.parse(value["as"]), date.fromisoformat(value["today"]), resolve.SPREAD, near
    )
    if not isinstance(result, resolve.MonthOf):
        raise ValueError(f"'{value['said']}': ask the user which month.")
    return result.first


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
        said, node = _checked(value, info)
        result = _resolved(said, node, info, resolve.LOOKUP)
        assert isinstance(result, resolve.Span)
        data["start_date"], data["end_date"] = result.start, result.end
        _note(info, said, _span(result.start, result.end))
        return data
