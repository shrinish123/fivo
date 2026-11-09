"""Lender early-warning board, consent, and the demo branch."""

from __future__ import annotations

from typing import Any

import pytest

from app.config import settings
from app.core.database import async_session_factory
from app.services import lender_service


@pytest.fixture(autouse=True)
def _lender_on(monkeypatch: pytest.MonkeyPatch) -> None:
    # The lender side is parked by default; these tests exercise it.
    monkeypatch.setattr(settings, "lender_demo_enabled", True)


async def _as(client, path: str) -> dict[str, Any]:
    resp = await client.post(f"/api/v1/auth/{path}")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    client.headers["Authorization"] = f"Bearer {body['access_token']}"
    return body["user"]


@pytest.mark.asyncio
async def test_demo_branch_board(client) -> None:
    staff = await _as(client, "demo-lender")
    assert staff["lender_id"] is not None and staff["is_demo"] is True

    board = (await client.get("/api/v1/lender/portfolio")).json()
    assert board["lender"]["name"] == "Sahyog Microfinance"
    assert board["kpis"]["enrolled"] == 40
    rows = board["borrowers"]
    risks = [r["risk"] for r in rows]
    assert risks == sorted(risks, reverse=True)  # riskiest first

    codes = {f["code"] for r in rows for f in r["flags"]}
    assert {"overdue", "cannot_pay", "emi_ratio", "spend_gt_income", "income_drop"} <= codes
    assert "missed_checkins" in codes
    on_track = [r for r in rows if not r["flags"]]
    assert len(on_track) >= 15
    assert board["kpis"]["flagged"] == len(rows) - len(on_track)
    assert 0 < board["kpis"]["checkin_rate"] <= 1

    top = rows[0]
    assert top["flags"][0]["severity"] == "high"
    detail = (await client.get(f"/api/v1/lender/borrowers/{top['user_id']}")).json()
    assert len(detail["weeks"]) == 8 and len(detail["checkin_days"]) == 14
    assert detail["payments"] and detail["dues"][0]["name"] == "Sahyog group loan"
    # Aggregates only: nothing in the detail names a purchase.
    assert "Groceries" not in str(detail) and "Hospital" not in str(detail)


@pytest.mark.asyncio
async def test_board_is_staff_only(client, auth_client) -> None:
    borrower_client, _ = auth_client
    assert (await borrower_client.get("/api/v1/lender/portfolio")).status_code == 403


@pytest.mark.asyncio
async def test_guest_consents_then_appears_and_can_revoke(client) -> None:
    await _as(client, "demo")
    links = (await client.get("/api/v1/sharing")).json()
    assert [(x["lender"], x["status"]) for x in links] == [("Sahyog Microfinance", "invited")]
    guest_headers = dict(client.headers)

    await _as(client, "demo-lender")
    staff_headers = dict(client.headers)
    before = (await client.get("/api/v1/lender/portfolio")).json()["kpis"]

    client.headers.update(guest_headers)
    shared = (await client.post(f"/api/v1/sharing/{links[0]['id']}", json={"share": True})).json()
    assert shared[0]["status"] == "active" and shared[0]["consented_at"]

    client.headers.update(staff_headers)
    after = (await client.get("/api/v1/lender/portfolio")).json()
    assert after["kpis"]["enrolled"] == before["enrolled"] + 1
    guest = next(r for r in after["borrowers"] if r["name"] == "Guest D.")
    assert guest["dues"][0]["name"] == "Bike loan"

    client.headers.update(guest_headers)
    await client.post(f"/api/v1/sharing/{links[0]['id']}", json={"share": False})
    client.headers.update(staff_headers)
    resp = await client.get(f"/api/v1/lender/borrowers/{guest['user_id']}")
    assert resp.status_code == 404  # revoked: gone from the lender's view


@pytest.mark.asyncio
async def test_demo_branch_regenerates_once_a_day(client) -> None:
    async with async_session_factory() as session:
        a = await lender_service.ensure_demo_lender(session)
        await session.commit()
        b = await lender_service.ensure_demo_lender(session)
        await session.commit()
        assert a.id == b.id and a.seeded_on == b.seeded_on


async def test_lender_demo_is_parked_by_default(client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "lender_demo_enabled", False)
    resp = await client.post("/api/v1/auth/demo-lender")
    assert resp.status_code == 404
    await _as(client, "demo")
    assert (await client.get("/api/v1/sharing")).json() == []
