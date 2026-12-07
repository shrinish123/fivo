"""Voice-call agent routes.

Two audiences:

- ``/voice-agent/tools/*`` and ``/voice-agent/webhook`` are called by
  Bolna, authenticated with the shared ``BOLNA_TOOL_TOKEN`` (Bearer header
  on tools — Bolna's ``api_token`` field; ``?token=`` on the webhook,
  which only takes a URL). Each tool endpoint turns Bolna's request into
  a call on the agent's tool registry (app/agent/tool_registry.py), on
  the voice_call surface. Tool failures come back as HTTP 200
  ``{"ok": false, "error": ...}`` so the agent can say what went wrong
  instead of the call stalling on a non-2xx.
- ``/voice-agent/calls`` and ``/voice-agent/web-call`` are called by the
  signed-in user from the app.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import tool_registry
from app.agent.tools import calls
from app.agent.tools.errors import ToolError
from app.config import settings
from app.core.database import get_session
from app.core.exceptions import UnauthorizedError
from app.dependencies import get_current_user
from app.models.user import User
from app.models.voice_call import VoiceCall
from app.services import (
    bolna_client,
    demo_service,
    review_service,
    streak_service,
    voice_call_service,
)

router = APIRouter(prefix="/voice-agent", tags=["voice-agent"])


def _check_token(presented: str | None) -> None:
    expected = settings.bolna_tool_token
    if not expected or not presented or not secrets.compare_digest(presented, expected):
        raise UnauthorizedError("Invalid Bolna token")


async def require_bolna_token(authorization: str | None = Header(default=None)) -> None:
    _check_token((authorization or "").removeprefix("Bearer ").strip() or None)


# ---------------------------------------------------------------------------
# Bolna tool endpoints
# ---------------------------------------------------------------------------


class ToolRequest(BaseModel):
    """Every tool carries the call id Bolna got in user_data at dial time."""

    fivo_call_id: str


class StageExpensesRequest(ToolRequest):
    expenses: str


class SelectStagedRequest(ToolRequest):
    which: str = "all"


class SpendingSummaryRequest(ToolRequest):
    period: Literal["today", "week", "month"] = "month"


class MarkDuePaidRequest(ToolRequest):
    # The [number] of the due in today_context's "Loan and card dues".
    which: int
    # Only when they paid something other than the amount due (e.g. a
    # card's minimum); Bolna may send "" for none.
    amount: float | None = None

    @field_validator("amount", mode="before")
    @classmethod
    def _blank_is_none(cls, v: Any) -> Any:
        return None if v in ("", "none", "null") else v


class RecordPromiseRequest(ToolRequest):
    # The due's [number] from "Loan and card dues".
    which: int
    # will_pay | partial | cannot
    intent: Literal["will_pay", "partial", "cannot"]
    amount: float | None = None
    # "today", "tomorrow" or YYYY-MM-DD.
    pay_by: str | None = None
    reason: str | None = None

    @field_validator("amount", "pay_by", "reason", mode="before")
    @classmethod
    def _blank_is_none(cls, v: Any) -> Any:
        return None if v in ("", "none", "null") else v


class SetWeeklyGoalRequest(ToolRequest):
    # A category name, or "all" for total spending.
    category: str = "all"
    # Bolna may send numbers as strings; pydantic coerces "2000".
    amount: float


class SetBudgetRequest(ToolRequest):
    # A category name, or "all" for the overall budget.
    category: str = "all"
    amount: float


async def _resolve(
    session: AsyncSession, fivo_call_id: str
) -> tuple[VoiceCall, User] | dict[str, Any]:
    """The call and its user, or the error to hand back to the agent."""
    try:
        return await voice_call_service.resolve_call(session, fivo_call_id)
    except ToolError as exc:
        return {"ok": False, "error": str(exc)}


async def _dispatch(
    session: AsyncSession, call: VoiceCall, user: User, name: str, args: dict[str, Any]
) -> dict[str, Any]:
    return await tool_registry.dispatch(
        name,
        args,
        session=session,
        user_id=user.id,
        session_id=call.session_id,
        surface=tool_registry.VOICE_CALL,
        call=call,
    )


async def _call_tool(
    session: AsyncSession, fivo_call_id: str, name: str, args: dict[str, Any]
) -> dict[str, Any]:
    """Run one registry tool for a call."""
    found = await _resolve(session, fivo_call_id)
    if isinstance(found, dict):
        return found
    return await _dispatch(session, *found, name, args)


def _numbers(which: str) -> list[int]:
    """Bolna's 'all' or '1,3' as the draft numbers the registry takes;
    none means all."""
    if which.strip().lower() in ("", "all"):
        return []
    tokens = which.replace(" ", "").split(",")
    for token in tokens:
        if not token.isdigit():
            raise ToolError(f"No staged expense number {token}")
    return [int(token) for token in tokens]


@router.post("/tools/get_today_context", dependencies=[Depends(require_bolna_token)])
async def tool_get_today_context(
    data: ToolRequest, session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    """Not a registry tool: on the agent core this is part of the prompt."""
    found = await _resolve(session, data.fivo_call_id)
    if isinstance(found, dict):
        return found
    return {"ok": True, **await voice_call_service.get_today_context(session, *found)}


@router.post("/tools/stage_expenses", dependencies=[Depends(require_bolna_token)])
async def tool_stage_expenses(
    data: StageExpensesRequest, session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    found = await _resolve(session, data.fivo_call_id)
    if isinstance(found, dict):
        return found
    call, user = found
    try:
        items = voice_call_service.spoken_items(user, data.expenses)
    except ToolError as exc:
        return {"ok": False, "error": str(exc)}
    return await _dispatch(session, call, user, "propose_create_transaction", {"items": items})


@router.post("/tools/confirm_staged", dependencies=[Depends(require_bolna_token)])
async def tool_confirm_staged(
    data: SelectStagedRequest, session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    try:
        numbers = _numbers(data.which)
    except ToolError as exc:
        return {"ok": False, "error": str(exc)}
    return await _call_tool(session, data.fivo_call_id, "confirm_proposals", {"numbers": numbers})


@router.post("/tools/discard_staged", dependencies=[Depends(require_bolna_token)])
async def tool_discard_staged(
    data: SelectStagedRequest, session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    try:
        numbers = _numbers(data.which)
    except ToolError as exc:
        return {"ok": False, "error": str(exc)}
    return await _call_tool(session, data.fivo_call_id, "discard_proposals", {"numbers": numbers})


@router.post("/tools/spending_summary", dependencies=[Depends(require_bolna_token)])
async def tool_spending_summary(
    data: SpendingSummaryRequest, session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    return await _call_tool(
        session, data.fivo_call_id, "spending_summary", {"period": data.period}
    )


@router.post("/tools/mark_due_paid", dependencies=[Depends(require_bolna_token)])
async def tool_mark_due_paid(
    data: MarkDuePaidRequest, session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    return await _call_tool(
        session, data.fivo_call_id, "mark_due_paid", data.model_dump(exclude={"fivo_call_id"})
    )


@router.post("/tools/record_promise", dependencies=[Depends(require_bolna_token)])
async def tool_record_promise(
    data: RecordPromiseRequest, session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    return await _call_tool(
        session, data.fivo_call_id, "record_promise", data.model_dump(exclude={"fivo_call_id"})
    )


@router.post("/tools/set_weekly_goal", dependencies=[Depends(require_bolna_token)])
async def tool_set_weekly_goal(
    data: SetWeeklyGoalRequest, session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    return await _call_tool(
        session,
        data.fivo_call_id,
        "set_weekly_goal",
        data.model_dump(exclude={"fivo_call_id"}),
    )


@router.post("/tools/set_budget", dependencies=[Depends(require_bolna_token)])
async def tool_set_budget(
    data: SetBudgetRequest, session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    """Bolna's agent reads the budget back and calls this after a yes, so
    the draft is made and saved in one request."""
    found = await _resolve(session, data.fivo_call_id)
    if isinstance(found, dict):
        return found
    call, user = found
    if not user.call_budget_edits:
        return {
            "ok": False,
            "error": (
                "Changing budgets on calls is off. They can turn it on in Settings, Fivo calls."
            ),
        }
    drafted = await _dispatch(
        session,
        call,
        user,
        "propose_set_budget",
        {"category": data.category, "amount": data.amount},
    )
    if not drafted["ok"]:
        return drafted
    # The new draft is the last one in the read-back.
    saved = await _dispatch(
        session, call, user, "confirm_proposals", {"numbers": [len(drafted["staged"])]}
    )
    if not saved["ok"]:
        # Don't leave a draft nobody was read: it would turn up in the
        # next read-back.
        await _dispatch(
            session, call, user, "discard_proposals", {"numbers": [len(drafted["staged"])]}
        )
        return saved
    budget = drafted["payload"]
    name = f"{budget['category_name']} budget"
    amount = calls.money(budget["amount"])
    previous = budget["previous_amount"]
    if previous is None:
        summary = f"{name} set to {amount} a month."
    else:
        summary = f"{name} changed from {calls.money(previous)} to {amount} a month."
    return {
        "ok": True,
        "budget": name,
        "amount": float(budget["amount"]),
        "previous": float(previous) if previous else None,
        "summary": summary,
    }


@router.post("/webhook")
async def bolna_webhook(
    request: Request,
    token: str | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> dict[str, bool]:
    _check_token(token)
    payload = await request.json()
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="Expected a JSON object")
    call = await voice_call_service.ingest_webhook(session, payload)
    return {"matched": call is not None}


# ---------------------------------------------------------------------------
# User-facing
# ---------------------------------------------------------------------------


class VoiceCallResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    session_id: uuid.UUID | None
    trigger: str
    # daily = evening check-in, review = weekly review.
    kind: str = "daily"
    call_date: date
    language: str
    status: str
    duration_seconds: int | None
    cost: Decimal | None
    recording_url: str | None
    error: str | None
    created_at: datetime
    # Expenses saved during this call (transactions.voice_call_id).
    expense_count: int = 0
    expense_total: Decimal = Decimal("0")


class CallTurn(BaseModel):
    role: Literal["assistant", "user"]
    text: str


class CallTransaction(BaseModel):
    id: uuid.UUID
    merchant_name: str
    amount: Decimal
    transaction_type: str
    category: str | None
    occurred_at: datetime


class VoiceCallDetailResponse(VoiceCallResponse):
    transcript: list[CallTurn]
    transactions: list[CallTransaction]


def _call_response(
    call: VoiceCall, totals: dict[uuid.UUID, tuple[int, Decimal]]
) -> VoiceCallResponse:
    count, total = totals.get(call.id, (0, Decimal("0")))
    return VoiceCallResponse.model_validate(call).model_copy(
        update={"expense_count": count, "expense_total": total}
    )


@router.post("/calls", response_model=VoiceCallResponse, status_code=201)
async def call_me_now(
    kind: Literal["daily", "review", "reminder"] = Query("daily"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceCallResponse:
    """Ring the signed-in user right now (the manual 'Call me' button)."""
    if user.is_demo:
        raise HTTPException(
            status_code=403, detail="Phone calls are off in the demo. Try Talk to Fivo instead."
        )
    if not user.phone_number:
        raise HTTPException(status_code=422, detail="Add a phone number in settings first")
    if not bolna_client.is_configured():
        raise HTTPException(status_code=503, detail="Calling is not configured on this server")
    call = await voice_call_service.start_call(session, user, trigger="manual", kind=kind)
    return _call_response(call, {})


class WebCallResponse(BaseModel):
    call: VoiceCallResponse
    # Bolna's minted Web Call SDK session, passed through unchanged —
    # single-use, ~120s TTL, so the browser must join right away.
    session: dict[str, Any]


@router.post("/web-call", response_model=WebCallResponse, status_code=201)
async def start_web_call(
    kind: Literal["daily", "review", "reminder"] = Query("daily"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> WebCallResponse:
    """Talk to the agent from the browser — no phone number needed.

    Creates the call row and mints the session the Web Call SDK joins
    with; the API key never leaves the server.
    """
    if not bolna_client.is_configured():
        raise HTTPException(status_code=503, detail="Calling is not configured on this server")
    if user.is_demo:
        await demo_service.check_web_call(session, user)
    try:
        call, web_session = await voice_call_service.start_web_call(session, user, kind)
    except bolna_client.BolnaError as exc:
        raise HTTPException(status_code=502, detail="Couldn't start the call, try again") from exc
    return WebCallResponse(call=_call_response(call, {}), session=web_session)


@router.post("/web-call/{call_id}/cancel", response_model=VoiceCallResponse)
async def cancel_web_call(
    call_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceCallResponse:
    """Called by the browser when a web call ends before it connected."""
    try:
        call = await voice_call_service.cancel_web_call(session, user.id, call_id)
    except ToolError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _call_response(call, {})


@router.get("/calls", response_model=list[VoiceCallResponse])
async def list_my_calls(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[VoiceCallResponse]:
    calls = await voice_call_service.list_calls(session, user.id)
    # Calls still "in flight" here may have missed their final webhook;
    # ask Bolna directly. Cheap in practice — normally zero or one row.
    for call in calls:
        if call.status not in voice_call_service.FINAL_STATUSES:
            await voice_call_service.sync_from_bolna(session, call)
    await session.commit()
    totals = await voice_call_service.expense_totals(session, [c.id for c in calls])
    return [_call_response(c, totals) for c in calls]


@router.get("/calls/{call_id}", response_model=VoiceCallDetailResponse)
async def get_my_call(
    call_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceCallDetailResponse:
    """One call with its transcript and the expenses it saved. Backfills
    from Bolna's execution API if our webhook copy is missing."""
    try:
        call = await voice_call_service.get_call(session, user.id, call_id)
    except ToolError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await voice_call_service.sync_from_bolna(session, call)
    await session.commit()
    txns = await voice_call_service.call_transactions(session, call)
    totals = await voice_call_service.expense_totals(session, [call.id])
    return VoiceCallDetailResponse(
        **_call_response(call, totals).model_dump(),
        transcript=[CallTurn(**t) for t in voice_call_service.transcript_turns(call)],
        transactions=[
            CallTransaction(
                id=t.id,
                merchant_name=t.merchant_name,
                amount=Decimal(t.amount),
                transaction_type=t.transaction_type,
                category=t.category.name if t.category else None,
                occurred_at=t.occurred_at,
            )
            for t in txns
        ],
    )


class WeeklyGoalResponse(BaseModel):
    label: str
    category: str | None
    amount: float
    spent: float
    left: float
    days_left: int
    start_date: date
    end_date: date
    is_over: bool
    # Set on a review and starting tomorrow.
    is_upcoming: bool


@router.get("/goal", response_model=WeeklyGoalResponse | None)
async def current_goal(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> WeeklyGoalResponse | None:
    """The goal set on the latest weekly review, with its progress: running,
    or starting tomorrow when the review was today."""
    goal = await review_service.latest_goal(session, user)
    if goal is None:
        return None
    return WeeklyGoalResponse.model_validate(
        await review_service.goal_progress(session, user, goal)
    )


class StreakDay(BaseModel):
    date: date
    # done = logged · missed · off = not a call day · today = not logged yet
    # · before = before the account existed
    status: Literal["done", "missed", "off", "today", "before"]


class StreakResponse(BaseModel):
    current: int
    best: int
    today_done: bool
    days: list[StreakDay]


@router.get("/streak", response_model=StreakResponse)
async def current_streak(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> StreakResponse:
    """Days in a row the user logged something, the best run, and the last
    two weeks. Shown only when users.streaks_enabled; computed either way."""
    return StreakResponse.model_validate(await streak_service.get_streak(session, user))


class CallStatsResponse(BaseModel):
    days: int
    # Calls that rang (picked up or not) in the window.
    calls: int
    answered: int
    answer_rate: float | None
    avg_seconds: int | None
    # Expenses and income saved on those calls.
    items_logged: int
    items_per_call: float | None
    days_logged: int
    by_kind: dict[str, int]


@router.get("/stats", response_model=CallStatsResponse)
async def call_stats(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CallStatsResponse:
    """How the last 30 days of calls went. Shown on the Calls page when
    users.call_stats_enabled; computed either way."""
    return CallStatsResponse.model_validate(await streak_service.call_stats(session, user))
