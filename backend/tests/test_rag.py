"""Tests for the RAG pipeline: embeddings, indexer, retriever, /rag endpoints."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest_asyncio

from app.core.database import async_session_factory
from app.models.account import Account
from app.models.category import Category
from app.models.embedding import EMBEDDING_DIM
from app.models.transaction import Transaction
from app.rag import embeddings, indexer, retriever

# Make Celery sync inside the API process for the /rag/reindex test
os.environ["FIVO_CELERY_EAGER"] = "1"


async def _seed_txns(user_id: uuid.UUID) -> dict[str, uuid.UUID]:
    async with async_session_factory() as session:
        account = Account(
            user_id=user_id,
            name="Checking",
            account_type="bank",
            currency="USD",
            balance=Decimal("0.00"),
            is_primary=True,
            is_active=True,
        )
        coffee = Category(user_id=user_id, name="Coffee", icon="☕", color="#a52")
        groceries = Category(user_id=user_id, name="Groceries", icon="🛒", color="#0f0")
        session.add_all([account, coffee, groceries])
        await session.flush()

        ts = datetime(date.today().year, date.today().month, 15, 12, tzinfo=UTC)
        rows = [
            Transaction(
                user_id=user_id,
                account_id=account.id,
                category_id=coffee.id,
                amount=Decimal("8.00"),
                transaction_type="expense",
                merchant_name="Starbucks",
                payment_method="card",
                status="completed",
                occurred_at=ts,
            ),
            Transaction(
                user_id=user_id,
                account_id=account.id,
                category_id=coffee.id,
                amount=Decimal("12.00"),
                transaction_type="expense",
                merchant_name="Blue Bottle Coffee",
                payment_method="card",
                status="completed",
                occurred_at=ts,
            ),
            Transaction(
                user_id=user_id,
                account_id=account.id,
                category_id=groceries.id,
                amount=Decimal("87.50"),
                transaction_type="expense",
                merchant_name="Whole Foods",
                payment_method="card",
                status="completed",
                occurred_at=ts,
            ),
        ]
        session.add_all(rows)
        await session.commit()
        return {
            "starbucks_id": rows[0].id,
            "bluebottle_id": rows[1].id,
            "wholefoods_id": rows[2].id,
            "coffee_cat": coffee.id,
        }


def test_embedding_stub_is_deterministic_and_dim_correct():
    embeddings.reset_for_tests()
    v1 = embeddings.embed("coffee at Starbucks")
    v2 = embeddings.embed("coffee at Starbucks")
    v3 = embeddings.embed("groceries at whole foods")
    assert len(v1) == EMBEDDING_DIM
    assert v1 == v2
    assert v1 != v3
    # Vectors must be L2-normalized so cosine distance is well-defined.
    norm = sum(x * x for x in v1) ** 0.5
    assert 0.95 < norm < 1.05


@pytest_asyncio.fixture
async def seeded(auth_client):
    client, user = auth_client
    ids = await _seed_txns(uuid.UUID(user["id"]))
    return client, user, ids


async def test_indexer_creates_one_row_per_transaction(seeded):
    client, user, ids = seeded
    async with async_session_factory() as session:
        n = await indexer.index_user_transactions(session, uuid.UUID(user["id"]))
        assert n == 3
        # Idempotent re-index updates rather than duplicates
        n2 = await indexer.index_user_transactions(session, uuid.UUID(user["id"]))
        assert n2 == 3


async def test_retriever_returns_relevant_hits(seeded):
    client, user, ids = seeded
    async with async_session_factory() as session:
        await indexer.index_user_transactions(session, uuid.UUID(user["id"]))
        hits = await retriever.similar_transactions(
            session, uuid.UUID(user["id"]), query="coffee", k=5
        )
    assert hits, "expected at least one hit"
    # Stub backend hashes tokens; "coffee" is a token in Blue Bottle's text
    # and in the Coffee category, so it should be in the top results.
    top_merchants = {h.merchant for h in hits[:2]}
    assert "Blue Bottle Coffee" in top_merchants or "Starbucks" in top_merchants


async def test_search_endpoint_requires_auth(client):
    resp = await client.get("/api/v1/rag/search", params={"q": "coffee"})
    assert resp.status_code in (401, 422)


async def test_search_endpoint_returns_hits(seeded):
    client, _, _ = seeded
    # Need to index first
    reindex = await client.post("/api/v1/rag/reindex")
    assert reindex.status_code == 202, reindex.text
    body = reindex.json()
    assert body["mode"] == "sync"
    assert body["indexed"] == 3

    search = await client.get("/api/v1/rag/search", params={"q": "coffee", "k": 3})
    assert search.status_code == 200
    hits = search.json()["hits"]
    assert hits
    merchants = {h["merchant"] for h in hits}
    assert merchants & {"Starbucks", "Blue Bottle Coffee"}


async def test_rag_isolated_per_user(seeded, make_user):
    client_a, _, _ = seeded
    await client_a.post("/api/v1/rag/reindex")

    token_b, _ = await make_user()
    resp = await client_a.get(
        "/api/v1/rag/search",
        params={"q": "coffee"},
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp.status_code == 200
    assert resp.json()["hits"] == []


async def test_create_transaction_auto_embeds(auth_client):
    """A transaction created through the API should land in the embeddings
    table without an explicit /rag/reindex (eager Celery handles it inline)."""
    from sqlalchemy import select

    from app.models.embedding import TransactionEmbedding

    client, _ = auth_client

    acc = (
        await client.post(
            "/api/v1/accounts",
            json={
                "name": "Test",
                "account_type": "bank",
                "currency": "USD",
                "balance": "0",
            },
        )
    ).json()
    txn_resp = await client.post(
        "/api/v1/transactions",
        json={
            "account_id": acc["id"],
            "merchant_name": "Peet's Coffee",
            "amount": 5.50,
            "transaction_type": "expense",
        },
    )
    assert txn_resp.status_code == 201, txn_resp.text
    txn_id = txn_resp.json()["id"]

    async with async_session_factory() as session:
        row = (
            await session.execute(
                select(TransactionEmbedding).where(
                    TransactionEmbedding.transaction_id == uuid.UUID(txn_id)
                )
            )
        ).scalar_one_or_none()
    assert row is not None, "expected an embedding row after transaction create"
    assert "Peet" in row.text


async def test_update_transaction_re_embeds_when_merchant_changes(auth_client):
    """Renaming a merchant should refresh the embedding row's text."""
    from sqlalchemy import select

    from app.models.embedding import TransactionEmbedding

    client, _ = auth_client

    acc = (
        await client.post(
            "/api/v1/accounts",
            json={"name": "T", "account_type": "bank", "currency": "USD", "balance": "0"},
        )
    ).json()
    txn = (
        await client.post(
            "/api/v1/transactions",
            json={
                "account_id": acc["id"],
                "merchant_name": "Old Name",
                "amount": 9,
                "transaction_type": "expense",
            },
        )
    ).json()
    txn_id = uuid.UUID(txn["id"])

    patched = await client.patch(
        f"/api/v1/transactions/{txn['id']}",
        json={"merchant_name": "Brand New Cafe"},
    )
    assert patched.status_code == 200, patched.text

    async with async_session_factory() as session:
        row = (
            await session.execute(
                select(TransactionEmbedding).where(TransactionEmbedding.transaction_id == txn_id)
            )
        ).scalar_one()
    assert "Brand New Cafe" in row.text
    assert "Old Name" not in row.text


async def test_chat_stream_includes_rag_block_in_system_prompt(seeded, monkeypatch):
    """Confirm chat assembly threads RAG context into the system prompt
    handed to ai_service.stream_chat."""
    from app.services import ai_service

    client, _, _ = seeded
    # First ensure transactions are indexed
    await client.post("/api/v1/rag/reindex")

    captured: dict[str, str] = {}

    async def fake_stream(messages, *, system=ai_service.SYSTEM_PROMPT, model=None, **_):
        captured["system"] = system
        yield "ok"

    monkeypatch.setattr(ai_service, "stream_chat", fake_stream)

    session = (await client.post("/api/v1/chat/sessions", json={})).json()
    sid = session["id"]
    await client.post(
        f"/api/v1/chat/sessions/{sid}/messages",
        json={"content": "How much did I spend on coffee?"},
    )
    async with client.stream("POST", f"/api/v1/chat/sessions/{sid}/stream") as resp:
        async for _ in resp.aiter_lines():
            pass

    assert "Relevant recent transactions" in captured.get("system", "")
    # The retrieval should surface at least one coffee-related row.
    assert ("Starbucks" in captured["system"]) or ("Blue Bottle" in captured["system"])
