"""Receipt uploads to /voice/command/parse: the scanned fields become the
draft directly, keeping the receipt's date, payment method and category."""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.services import ai_service
from app.services.voice_command_service import _receipt_time

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture(autouse=True)
def _stub_storage(monkeypatch):
    from app.core import storage

    async def fake_upload(key, data, ct):
        return f"memory://{key}"

    monkeypatch.setattr(storage, "upload_bytes", fake_upload)


async def _setup(client, timezone: str = "Asia/Kolkata") -> dict:
    assert (await client.patch("/api/v1/users/me", json={"timezone": timezone})).status_code == 200
    return (
        await client.post(
            "/api/v1/accounts",
            json={
                "name": "Primary",
                "account_type": "bank",
                "currency": "INR",
                "balance": "0",
                "is_primary": True,
            },
        )
    ).json()


def _scan(monkeypatch, receipt: dict, seen: dict | None = None):
    async def fake(image_bytes, *, content_type, categories=(), user_id=None):
        if seen is not None:
            seen["categories"] = list(categories)
        return receipt

    monkeypatch.setattr(ai_service, "parse_receipt_image", fake)


async def _upload(client):
    files = {"file": ("bill.png", io.BytesIO(PNG), "image/png")}
    return await client.post("/api/v1/voice/command/parse", files=files)


@pytest.mark.asyncio
async def test_receipt_fields_go_straight_into_the_draft(auth_client, monkeypatch):
    client, _ = auth_client
    acc = await _setup(client)
    seen: dict = {}
    _scan(
        monkeypatch,
        {
            "merchant_name": "Cafe Coffee Day",
            "amount": 693.0,
            "transaction_type": "expense",
            "occurred_at": "2026-12-06T13:42:00",
            "payment_method": "upi",
            "description": "Cappuccino x2, Veg Sandwich, Brownie",
            "category_hint": "Food & Dining",
            "confidence": "high",
        },
        seen,
    )

    resp = await _upload(client)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    draft = body["draft"]
    assert body["intent"] == "add_transaction" and body["currency"] == "INR"
    assert draft["account_id"] == acc["id"]
    assert draft["merchant_name"] == "Cafe Coffee Day"
    assert draft["amount"] == "693.00"
    assert draft["payment_method"] == "upi"
    assert draft["description"] == "Cappuccino x2, Veg Sandwich, Brownie"
    # 13:42 in India is 08:12 UTC, on the receipt's own day.
    assert datetime.fromisoformat(draft["occurred_at"]) == datetime(2026, 12, 6, 8, 12, tzinfo=UTC)
    assert "$" not in body["transcript"]
    # The model was offered the real categories and its pick resolved.
    assert "Food & Dining" in seen["categories"]
    cats = (await client.get("/api/v1/categories")).json()
    cats = cats if isinstance(cats, list) else cats.get("categories", cats.get("items", []))
    food = next(c["id"] for c in cats if c["name"] == "Food & Dining")
    assert draft["category_id"] == food

    commit = await client.post("/api/v1/voice/commit", json={"draft": draft})
    assert commit.status_code == 201, commit.text
    txn = commit.json()["transaction"]
    assert txn["payment_method"] == "upi"
    assert txn["occurred_at"].startswith("2026-12-06")


@pytest.mark.asyncio
async def test_receipt_without_a_total_returns_an_error_not_a_draft(auth_client, monkeypatch):
    client, _ = auth_client
    await _setup(client)
    _scan(monkeypatch, {"merchant_name": "Shop", "confidence": "medium"})
    body = (await _upload(client)).json()
    assert body["draft"] is None and "total" in body["error"]


@pytest.mark.asyncio
async def test_unreadable_receipt_is_a_422(auth_client, monkeypatch):
    client, _ = auth_client
    await _setup(client)
    _scan(monkeypatch, {"error": "not a receipt", "confidence": "low"})
    resp = await _upload(client)
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "RECEIPT_UNREADABLE"


def test_receipt_time():
    now = datetime.now(UTC)
    # A date alone stays on its day in the user's own timezone, at either extreme.
    for tz in ("Pacific/Kiritimati", "Pacific/Pago_Pago"):
        local = _receipt_time("2026-12-06", tz).astimezone(ZoneInfo(tz))
        assert local.date().isoformat() == "2026-12-06"
    # An explicit zone is kept; an unknown timezone falls back to UTC.
    assert _receipt_time("2026-12-06T10:00:00+05:30", "UTC") == datetime(
        2026, 12, 6, 4, 30, tzinfo=UTC
    )
    assert _receipt_time("2026-12-06T10:00:00", "Not/AZone") == datetime(
        2026, 12, 6, 10, tzinfo=UTC
    )
    # Missing, unreadable and future dates give now.
    for raw in (None, "", "06/12/2026", (now + timedelta(days=30)).isoformat()):
        assert abs(_receipt_time(raw, "UTC") - now) < timedelta(seconds=5)
