"""Admin view of the model gateway: every target's state, today's usage
and the off switch. Guarded by ``X-Admin-Token``; with no ``ADMIN_TOKEN``
set, the endpoints answer 404."""

from __future__ import annotations

import hmac
import time
from datetime import UTC, datetime
from datetime import time as dtime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import gateway
from app.config import settings
from app.core.database import get_session
from app.models.llm_call import LLMCall

router = APIRouter(prefix="/admin/gateway", tags=["admin"])


def _admin(x_admin_token: str = Header(default="")) -> None:
    if not settings.admin_token:
        raise HTTPException(status_code=404, detail="Not Found")
    if not hmac.compare_digest(x_admin_token.encode(), settings.admin_token.encode()):
        raise HTTPException(status_code=401, detail="Invalid admin token")


class SwitchBody(BaseModel):
    state: Literal["on", "paused", "off"]


@router.get("", dependencies=[Depends(_admin)])
async def overview(session: AsyncSession = Depends(get_session)) -> dict[str, object]:
    gw = gateway.get()
    cat = gw.catalogue
    since = datetime.combine(datetime.now(UTC).date(), dtime.min, tzinfo=UTC)
    rows = (
        await session.execute(
            select(
                LLMCall.provider,
                LLMCall.model,
                LLMCall.outcome,
                func.count(),
                func.coalesce(func.sum(LLMCall.tokens_in), 0),
                func.coalesce(func.sum(LLMCall.tokens_out), 0),
                func.coalesce(func.sum(LLMCall.cost), 0),
                func.sum(LLMCall.list_cost),
            )
            .where(LLMCall.created_at >= since)
            .group_by(LLMCall.provider, LLMCall.model, LLMCall.outcome)
        )
    ).all()
    ledger: dict[str, dict[str, Any]] = {}
    for prov_id, model, outcome, n, t_in, t_out, cost, list_cost in rows:
        key = next(
            (t.id for t in cat.targets.values() if t.provider == prov_id and t.model == model),
            f"{prov_id}/{model}",
        )
        entry = ledger.setdefault(
            key, {"calls": {}, "tokens_in": 0, "tokens_out": 0, "cost": 0.0, "list_cost": 0.0}
        )
        entry["calls"][outcome] = n
        entry["tokens_in"] += int(t_in or 0)
        entry["tokens_out"] += int(t_out or 0)
        entry["cost"] += float(cost or 0)
        entry["list_cost"] += float(list_cost or 0)

    targets = []
    for t in cat.targets.values():
        provider = cat.providers[t.provider]
        blk = await gw.health.block(
            t.id, budget_usd=t.daily_budget_usd, daily_requests=t.daily_requests
        )
        configured = gw.keys(provider, gateway.Request(route="", messages=[])) is not None
        targets.append(
            {
                "id": t.id,
                "model": t.model,
                "data_use": provider.data_use,
                "configured": configured,
                "state": "unconfigured" if not configured else (blk.reason if blk else "healthy"),
                "until": (
                    datetime.fromtimestamp(blk.until, UTC).isoformat()
                    if blk and blk.until
                    else None
                ),
                "seconds_left": round(blk.until - time.time()) if blk and blk.until else None,
                "today_counter": await gw.health.today(t.id),
                "today_ledger": ledger.get(t.id),
                "daily_budget_usd": t.daily_budget_usd,
                "note": t.note,
            }
        )
    routes = {
        r.id: [t.id for t in cat.order(r.id, datetime.now(UTC).date())]
        for r in cat.routes.values()
    }
    return {
        "enabled": settings.gateway_enabled,
        "customer_safe_only": settings.gateway_customer_safe_only,
        "routes": routes,
        "targets": targets,
    }


@router.post("/targets/{target_id:path}/switch", dependencies=[Depends(_admin)])
async def switch(target_id: str, body: SwitchBody) -> dict[str, str]:
    gw = gateway.get()
    if target_id not in gw.catalogue.targets:
        raise HTTPException(status_code=404, detail="Unknown target")
    await gw.health.switch(target_id, body.state)
    return {"target": target_id, "state": body.state}
