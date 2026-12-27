"""remember and forget: what the user asked the chat agent to keep in mind
(app/services/fact_service.py)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from pydantic.json_schema import SkipJsonSchema
from sqlalchemy.ext.asyncio import AsyncSession

from app.guardrails import note_scope
from app.services import fact_service


class RememberArgs(BaseModel):
    text: str = Field(
        ...,
        min_length=2,
        max_length=300,
        description=(
            "What to keep in mind, short and in the user's terms, every figure exactly as "
            "they gave it: 'Goa trip set-aside is 3,500, not 3,000', 'leave rent out of "
            "spending totals'."
        ),
    )
    kind: Literal["correction", "plan", "rule"] = Field(
        ...,
        description=(
            "correction: something said earlier was wrong. plan: an amount set aside, a "
            "target, something they mean to do. rule: how to answer them from now on."
        ),
    )
    every_chat: bool = Field(
        default=False,
        description="True only when they say it holds in every chat ('always', 'from now on').",
    )
    replaces: str | None = Field(
        default=None,
        description="The id of a KEPT IN MIND fact this one corrects or updates.",
    )
    # Set by Fivo, never by the model: the user's message, Fivo's line
    # before it, and the turn, for the check of where the note holds.
    said: SkipJsonSchema[str] = ""
    fivo_line: SkipJsonSchema[str] = ""
    turn_id: SkipJsonSchema[str] = ""

    @field_validator("text")
    @classmethod
    def _squash(cls, v: str) -> str:
        return " ".join(v.split())


class ForgetArgs(BaseModel):
    fact_id: str = Field(..., description="The id of the KEPT IN MIND fact to drop.")


ASK_EVERY_CHAT = (
    "Not kept yet: the note this changes holds in every chat. Ask one yes-or-no "
    'question naming every chat, like "Should I change it in every chat too?"; then '
    "call remember again with their answer (every_chat true on a yes). Don't say "
    "anything was kept."
)


async def remember(
    args: RememberArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    replaces = None
    if args.replaces:
        replaces = await fact_service.find(session, user_id, args.replaces, session_id)
        if replaces is None:
            return {
                "ok": False,
                "error": f"No kept fact has the id {args.replaces!r}. Check KEPT IN MIND.",
            }
    every_chat = False
    changes_every_chat = replaces is not None and replaces.session_id is None
    if args.every_chat or changes_every_chat:
        # Only the user's own words may make a note hold in every chat.
        scope = await note_scope.judge(
            args.said, args.fivo_line, user_id=str(user_id), turn_id=args.turn_id
        )
        every_chat = scope == "every_chat"
        if (
            changes_every_chat
            and scope not in ("every_chat", "this_chat")
            and not fact_service.asked_every_chat(args.fivo_line)
        ):
            # "Salary is 80k, not 70k" may be meant for every chat: ask
            # before keeping anything. Asked already: it stays in this chat.
            return {"ok": False, "asks_every_chat": True, "error": ASK_EVERY_CHAT}
    fact = await fact_service.add(
        session,
        user_id,
        session_id,
        kind=args.kind,
        text=args.text,
        source="tool",
        every_chat=every_chat,
        replaces=replaces,
    )
    where = "every chat" if fact.session_id is None else "this chat"
    return {
        "summary": f"Kept in mind for {where}: {fact.text}",
        "fact_id": fact_service.short_id(fact),
        **({"replaced": args.replaces} if replaces is not None else {}),
    }


async def forget(
    args: ForgetArgs,
    *,
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    fact = await fact_service.find(session, user_id, args.fact_id, session_id)
    if fact is None:
        return {"ok": False, "error": f"No kept fact has the id {args.fact_id!r}."}
    await fact_service.drop(session, fact)
    return {"summary": f"No longer keeping in mind: {fact.text}"}
