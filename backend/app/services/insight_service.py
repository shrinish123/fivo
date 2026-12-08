import asyncio
import json
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import local_time
from app.core.exceptions import NotFoundError, ValidationError
from app.models.insight import Insight
from app.models.transaction import Transaction
from app.schemas.insight import INSIGHT_STATUSES, INSIGHT_TYPES, InsightResponse
from app.services import ai_service, analytics_service

logger = logging.getLogger(__name__)


INSIGHT_SYSTEM_PROMPT = """You are Fivo, a senior personal-finance analyst.
You receive a user's monthly financial snapshot as JSON and return targeted,
actionable insights. Be concise and concrete; avoid hedging language.

Return JSON of the form:
{
  "insights": [
    {
      "insight_type": "spending_pattern" | "savings_opportunity" | "subscription_optimization" | "budget_alert" | "trend_analysis" | "yield_opportunity",
      "title": "short headline (max 80 chars)",
      "description": "1-2 sentence explanation referencing the numbers",
      "impact_value": optional numeric amount the user would save/affect,
      "impact_percentage": optional percentage 0-100,
      "category": optional category name from the snapshot,
      "action_type": optional one of "cancel_subscription" | "consolidate" | "rebalance" | "reduce_spending"
    }
  ]
}

CRITICAL — currency formatting:
- The user's currency is given as `currency` in the snapshot context (e.g.
  "INR", "USD", "EUR").
- When you mention any amount in `description` or `title`, ALWAYS write it
  using the ISO currency CODE prefix, like "INR 235000" or "EUR 12.50".
- NEVER use the "$" symbol. NEVER use other symbols like "₹", "€", "£".
  Always use the 3-letter code. The frontend formats currency for display;
  your job is to produce text that doesn't lie if the user later switches
  the currency rendering.

Produce 2-5 insights total. Skip insights you cannot justify from the data.
Return ONLY valid JSON — no markdown, no commentary."""


async def _resolve_currency(session: AsyncSession, user_id: uuid.UUID) -> str:
    """The currency this user's transactions are denominated in (the primary
    account's currency, falling back to the user's preferred_currency)."""
    from app.models.account import Account
    from app.models.user import User

    primary = (
        (
            await session.execute(
                select(Account)
                .where(Account.user_id == user_id, Account.is_active.is_(True))
                .order_by(Account.is_primary.desc(), Account.created_at)
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    if primary:
        return primary.currency
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    return user.preferred_currency if user else "USD"


async def _build_context(
    session: AsyncSession, user_id: uuid.UUID, *, month: str
) -> dict[str, Any]:
    summary = await analytics_service.monthly_summary(session, user_id, month=month)
    today = await local_time.today_of(session, user_id)
    year, m = int(month.split("-")[0]), int(month.split("-")[1])
    import calendar

    last_day = calendar.monthrange(year, m)[1]
    breakdown = await analytics_service.category_breakdown(
        session,
        user_id,
        date_from=date(year, m, 1),
        date_to=date(year, m, last_day),
        transaction_type="expense",
        limit=20,
    )
    budget_view = await analytics_service.budget_vs_actual(session, user_id, month=month)
    trend = await analytics_service.spending_trend(session, user_id, months=6, ending=today)
    currency = await _resolve_currency(session, user_id)
    return {
        "month": month,
        # The LLM is instructed to use this code as a prefix instead of "$"
        "currency": currency,
        "summary": summary.model_dump(mode="json"),
        "expense_by_category": [i.model_dump(mode="json") for i in breakdown.items],
        "budgets": [i.model_dump(mode="json") for i in budget_view.items],
        "trend": [p.model_dump(mode="json") for p in trend.months],
    }


def _stub_insights(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """Deterministic fallback when no API key is configured. Uses the
    currency code from the context rather than a hardcoded $."""
    cur = str(ctx.get("currency") or "USD")
    cats = ctx.get("expense_by_category") or []
    out: list[dict[str, Any]] = []
    if cats:
        top = cats[0]
        out.append(
            {
                "insight_type": "spending_pattern",
                "title": f"Top spend: {top['category_name']}",
                "description": (
                    f"You spent {cur} {top['amount']:.2f} on {top['category_name']} "
                    f"this month ({top['percentage']:.0f}% of total expense)."
                ),
                "impact_value": top["amount"],
                "impact_percentage": top["percentage"],
                "category": top["category_name"],
                "action_type": "reduce_spending",
            }
        )
    summary = ctx.get("summary") or {}
    if summary.get("net", 0) < 0:
        out.append(
            {
                "insight_type": "budget_alert",
                "title": "Spending exceeds income",
                "description": (
                    f"Net cashflow is negative {cur} {abs(summary['net']):.2f} this month."
                ),
                "impact_value": abs(summary["net"]),
                "action_type": "reduce_spending",
            }
        )
    return out


def _coerce_insight_dict(raw: dict[str, Any]) -> dict[str, Any] | None:
    itype = str(raw.get("insight_type") or "").strip()
    if itype not in INSIGHT_TYPES:
        return None
    title = str(raw.get("title") or "").strip()
    desc = str(raw.get("description") or "").strip()
    if not title or not desc:
        return None
    return {
        "insight_type": itype,
        "title": title[:200],
        "description": desc,
        "impact_value": _as_float(raw.get("impact_value")),
        "impact_percentage": _as_float(raw.get("impact_percentage")),
        "category": (str(raw["category"])[:50] if raw.get("category") else None),
        "action_type": (str(raw["action_type"])[:50] if raw.get("action_type") else None),
        "data": None,
    }


def _as_float(v: object) -> float | None:
    if v is None:
        return None
    try:
        return float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


async def generate_for_user(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    month: str | None = None,
    replace_active: bool = True,
) -> list[InsightResponse]:
    today = await local_time.today_of(session, user_id)
    target_month = month or f"{today.year:04d}-{today.month:02d}"

    ctx = await _build_context(session, user_id, month=target_month)

    # Ask the LLM, fall back to the stub if it's unreachable or the key is empty.
    raw_items: list[dict[str, Any]] = []
    try:
        response = await ai_service.complete_json(
            [{"role": "user", "content": json.dumps(ctx)}],
            system=INSIGHT_SYSTEM_PROMPT,
            temperature=0.3,
            user_id=user_id,
            surface="insights",
        )
        if isinstance(response, dict) and isinstance(response.get("insights"), list):
            raw_items = response["insights"]
    except ai_service.AIServiceError as exc:
        logger.warning("insight generation upstream failed: %s; using stub", exc)

    if not raw_items:
        raw_items = _stub_insights(ctx)

    if replace_active:
        existing = await session.execute(
            select(Insight).where(Insight.user_id == user_id, Insight.status == "active")
        )
        for row in existing.scalars().all():
            row.status = "dismissed"
        await session.flush()

    created: list[Insight] = []
    for raw in raw_items[:5]:
        normalized = _coerce_insight_dict(raw)
        if not normalized:
            continue
        normalized["data"] = {"context_month": target_month}
        ins = Insight(user_id=user_id, **normalized)
        session.add(ins)
        created.append(ins)

    await session.flush()
    await session.commit()

    return [InsightResponse.model_validate(i) for i in created]


# Users whose insights are being rewritten in the background right now,
# when each was last started, and the tasks doing it. All in this
# process's memory: the service runs as one worker. With more than one,
# two workers could each start a rewrite for the same user.
_refreshing: set[uuid.UUID] = set()
_started: dict[uuid.UUID, datetime] = {}
_tasks: set[asyncio.Task[None]] = set()
# A rewrite is not started again this soon after the last one unless the
# user's transactions have changed since: one that produced nothing would
# otherwise call the model on every page load.
RETRY_AFTER = timedelta(seconds=60)


async def refresh_in_background(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """Rewrite the user's insights without making a request wait for the
    model. True if a rewrite is running (now started, or already under
    way); False if one ran moments ago and nothing has changed since, so
    there is nothing new coming."""
    if user_id in _refreshing:
        return True
    now = datetime.now(UTC)
    for other, at in list(_started.items()):
        if now - at >= RETRY_AFTER:
            del _started[other]  # no longer holds anything back
    last = _started.get(user_id)
    if last is not None and not await transactions_changed_since(session, user_id, last):
        return False
    _refreshing.add(user_id)
    _started[user_id] = now
    task = asyncio.create_task(_refresh(user_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return True


async def _refresh(user_id: uuid.UUID) -> None:
    from app.core.database import async_session_factory

    try:
        async with async_session_factory() as session:
            await generate_for_user(session, user_id)
    except Exception:  # noqa: BLE001 - a background job: logged, never raised
        logger.warning("background insight refresh failed for %s", user_id, exc_info=True)
    finally:
        _refreshing.discard(user_id)


async def settle() -> None:
    """Wait for the rewrites under way (tests, shutdown)."""
    while _tasks:
        await asyncio.gather(*list(_tasks), return_exceptions=True)


def forget_recent() -> None:
    """Drop the record of recent rewrites (tests start clean)."""
    _started.clear()


async def transactions_changed_since(
    session: AsyncSession, user_id: uuid.UUID, since: datetime
) -> bool:
    """Whether any of the user's transactions was added or edited after
    ``since`` — i.e. insights written then may no longer hold."""
    latest = await session.scalar(
        select(func.max(Transaction.updated_at)).where(Transaction.user_id == user_id)
    )
    return latest is not None and latest > since


async def list_for_user(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    status: str | None = None,
    limit: int = 20,
) -> list[InsightResponse]:
    stmt = (
        select(Insight)
        .where(Insight.user_id == user_id)
        .order_by(desc(Insight.created_at))
        .limit(limit)
    )
    if status is not None:
        if status not in INSIGHT_STATUSES:
            raise ValidationError(f"Invalid status '{status}'")
        stmt = stmt.where(Insight.status == status)
    result = await session.execute(stmt)
    return [InsightResponse.model_validate(i) for i in result.scalars().all()]


async def update_status(
    session: AsyncSession,
    user_id: uuid.UUID,
    insight_id: uuid.UUID,
    new_status: str,
) -> InsightResponse:
    if new_status not in INSIGHT_STATUSES:
        raise ValidationError(f"Invalid status '{new_status}'")
    result = await session.execute(
        select(Insight).where(Insight.id == insight_id, Insight.user_id == user_id)
    )
    insight = result.scalar_one_or_none()
    if not insight:
        raise NotFoundError("Insight", str(insight_id))
    insight.status = new_status
    await session.flush()
    await session.refresh(insight)
    return InsightResponse.model_validate(insight)
