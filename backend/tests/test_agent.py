"""Agent service unit + integration tests.

Strategy:
  - Envelope schema rules — exercise pydantic validators directly.
  - Tool registry dispatch — call ``tool_registry.dispatch`` with a known
    args shape and assert ``{ok: True, ...}``.
  - End-to-end SSE — call ``POST /agent/messages`` and assert the wire
    stream emits ``message.created`` → ``text.delta`` → ``done`` (with
    GROQ_API_KEY unset, the planner exits final=true on round 1 and the
    reply stream yields the dev-stub).
"""

from __future__ import annotations

import json
import uuid

import pytest

from app.agent.envelope import Envelope

# --- Envelope rules ----------------------------------------------------------


def test_envelope_final_with_tools_is_invalid() -> None:
    with pytest.raises(ValueError, match="tools"):
        Envelope.model_validate(
            {
                "thought": "t",
                "tools": [{"name": "list_transactions", "args": {}}],
                "proposal": None,
                "step_summary": "looking",
                "final": True,
            }
        )


def test_envelope_proposal_without_final_is_invalid() -> None:
    with pytest.raises(ValueError, match="proposal"):
        Envelope.model_validate(
            {
                "thought": "t",
                "tools": [],
                "proposal": {"kind": "transaction", "payload": {}},
                "step_summary": "x",
                "final": False,
            }
        )


def test_envelope_non_final_requires_step_summary() -> None:
    with pytest.raises(ValueError, match="step_summary"):
        Envelope.model_validate(
            {
                "thought": "t",
                "tools": [{"name": "list_transactions", "args": {}}],
                "proposal": None,
                "step_summary": "",
                "final": False,
            }
        )


def test_envelope_valid_final_no_tools() -> None:
    env = Envelope.model_validate(
        {
            "thought": "all done",
            "tools": [],
            "proposal": None,
            "step_summary": "",
            "final": True,
        }
    )
    assert env.final is True
    assert env.tools == []


# --- Tool registry dispatch -------------------------------------------------


@pytest.mark.asyncio
async def test_dispatch_unknown_tool_returns_error(auth_client) -> None:
    """Unknown name → {ok: False} with a list of valid tools in the error."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory

    _, user_dict = auth_client
    async with async_session_factory() as db:
        result = await dispatch(
            "totally_made_up",
            {},
            session=db,
            user_id=uuid.UUID(user_dict["id"]),
        )
    assert result["ok"] is False
    assert "totally_made_up" in result["error"]
    assert "list_transactions" in result["error"]


@pytest.mark.asyncio
async def test_dispatch_list_transactions_returns_summary(auth_client) -> None:
    """Real tool dispatch on an empty user → summary says "Found 0"."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory

    _, user_dict = auth_client
    async with async_session_factory() as db:
        result = await dispatch(
            "list_transactions",
            {"limit": 5},
            session=db,
            user_id=uuid.UUID(user_dict["id"]),
        )
    assert result["ok"] is True
    assert result["count"] == 0
    assert "Found 0" in result["summary"]


# --- SSE end-to-end ---------------------------------------------------------


@pytest.mark.asyncio
async def test_agent_messages_streams_events(auth_client) -> None:
    """With GROQ_API_KEY unset the planner exits final=true round 1, the
    reply pass yields the dev-stub, and we get message.created + text.delta
    + done frames on the wire."""
    client, _ = auth_client
    async with client.stream(
        "POST",
        "/api/v1/agent/messages",
        json={"content": "say hi please"},
    ) as resp:
        assert resp.status_code == 200
        events: list[tuple[str, dict]] = []
        buf = ""
        async for chunk in resp.aiter_text():
            buf += chunk
            while "\n\n" in buf:
                raw, buf = buf.split("\n\n", 1)
                name = ""
                data = ""
                for line in raw.splitlines():
                    if line.startswith("event:"):
                        name = line.removeprefix("event:").strip()
                    elif line.startswith("data:"):
                        data += line.removeprefix("data:").strip()
                if data:
                    events.append((name, json.loads(data)))

    types = [name for name, _ in events]
    assert "message.created" in types
    assert "text.delta" in types
    assert "done" in types

    # message.created should include the session_id we just minted.
    created = next(d for n, d in events if n == "message.created")
    assert uuid.UUID(created["session_id"])


# --- P2 read-tool fan-out ---------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,args,expected_key",
    [
        ("list_recurring", {}, "items"),
        ("list_budgets", {}, "items"),
        ("list_accounts", {}, "items"),
        (
            "category_breakdown",
            {"start_date": "2026-01-01", "end_date": "2026-12-31"},
            "items",
        ),
        ("spending_trend", {"months": 3}, "points"),
        ("search_merchants", {"query": "test"}, "items"),
    ],
)
async def test_dispatch_reads_empty_user_returns_ok(auth_client, name, args, expected_key) -> None:
    """Each read tool on an empty user → {ok: True} with the expected key
    and a non-empty summary string. Validates registration + args
    schema + handler wiring in one shot."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory

    _, user_dict = auth_client
    async with async_session_factory() as db:
        result = await dispatch(
            name,
            args,
            session=db,
            user_id=uuid.UUID(user_dict["id"]),
        )
    assert result["ok"] is True, f"{name} failed: {result}"
    assert expected_key in result, f"{name} missing {expected_key}: {result}"
    assert isinstance(result["summary"], str) and result["summary"]


@pytest.mark.asyncio
async def test_dispatch_get_transaction_missing_returns_error(auth_client) -> None:
    """get_transaction on a random UUID → ok: False (not a crash)."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory

    _, user_dict = auth_client
    async with async_session_factory() as db:
        result = await dispatch(
            "get_transaction",
            {"transaction_id": str(uuid.uuid4())},
            session=db,
            user_id=uuid.UUID(user_dict["id"]),
        )
    assert result["ok"] is False
    assert "raised" in result["error"] or "not found" in result["error"].lower()


# --- P3 proposal lifecycle ---------------------------------------------------


async def _make_account(client) -> str:
    """Mirror of test_recurring._make_account so the test file stays
    self-contained."""
    resp = await client.post(
        "/api/v1/accounts",
        json={"name": "Main", "account_type": "bank", "balance": 1000.0},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


@pytest.mark.asyncio
async def test_propose_recurring_persists_agent_proposal(auth_client) -> None:
    """The tool dispatch builds + persists an agent_proposals row and
    returns its id + payload."""
    from sqlalchemy import select

    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.agent_proposal import AgentProposal
    from app.models.chat import ChatSession

    client, user_dict = auth_client
    await _make_account(client)

    user_id = uuid.UUID(user_dict["id"])
    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        session_id = chat.id

        result = await dispatch(
            "propose_create_recurring",
            {
                "merchant": "Netflix",
                "amount": 199,
                "frequency": "monthly",
            },
            session=db,
            user_id=user_id,
            session_id=session_id,
        )
        assert result["ok"] is True, result
        assert result["kind"] == "recurring"
        assert "proposal_id" in result
        proposal_id = result["proposal_id"]

        proposal = (
            await db.execute(
                select(AgentProposal).where(AgentProposal.id == uuid.UUID(proposal_id))
            )
        ).scalar_one_or_none()
        assert proposal is not None
        assert proposal.status == "proposed"
        assert proposal.kind == "recurring"
        assert proposal.payload["merchant_name"] == "Netflix"
        assert proposal.payload["frequency"] == "monthly"


@pytest.mark.asyncio
async def test_commit_proposal_creates_recurring_rule(auth_client) -> None:
    """POST /agent/proposals/{id}/commit dispatches into the recurring
    service and flips status to 'committed'."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession

    client, user_dict = auth_client
    await _make_account(client)
    user_id = uuid.UUID(user_dict["id"])

    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_create_recurring",
            {"merchant": "Spotify", "amount": 119, "frequency": "monthly"},
            session=db,
            user_id=user_id,
            session_id=chat.id,
        )
        await db.commit()
        proposal_id = result["proposal_id"]

    resp = await client.post(
        f"/api/v1/agent/proposals/{proposal_id}/commit",
        json={"edits": {"amount": "129"}},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["proposal"]["status"] == "committed"
    assert body["proposal"]["result_id"]
    # Edits were respected — the rule rolled up at 129, not 119.
    assert float(body["resource"]["amount"]) == 129
    # And the rule is now visible in the regular list.
    listed = (await client.get("/api/v1/recurring")).json()
    assert any(r["merchant_name"] == "Spotify" for r in listed)


@pytest.mark.asyncio
async def test_cancel_proposal_flips_status(auth_client) -> None:
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession

    client, user_dict = auth_client
    await _make_account(client)
    user_id = uuid.UUID(user_dict["id"])
    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_create_recurring",
            {"merchant": "Cancel-me", "amount": 50, "frequency": "weekly"},
            session=db,
            user_id=user_id,
            session_id=chat.id,
        )
        await db.commit()
        proposal_id = result["proposal_id"]

    resp = await client.post(f"/api/v1/agent/proposals/{proposal_id}/cancel")
    assert resp.status_code == 200, resp.text
    assert resp.json()["proposal"]["status"] == "cancelled"

    # Idempotent: a second cancel is a no-op.
    resp2 = await client.post(f"/api/v1/agent/proposals/{proposal_id}/cancel")
    assert resp2.status_code == 200


@pytest.mark.asyncio
async def test_commit_expired_proposal_rejected(auth_client) -> None:
    """Manually backdate expires_at — commit should fail 422 and flip to 'expired'."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.agent_proposal import AgentProposal
    from app.models.chat import ChatSession

    client, user_dict = auth_client
    await _make_account(client)
    user_id = uuid.UUID(user_dict["id"])
    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_create_recurring",
            {"merchant": "Stale", "amount": 10, "frequency": "monthly"},
            session=db,
            user_id=user_id,
            session_id=chat.id,
        )
        proposal_id = result["proposal_id"]
        # Push expires_at into the past.
        proposal = (
            await db.execute(
                select(AgentProposal).where(AgentProposal.id == uuid.UUID(proposal_id))
            )
        ).scalar_one()
        proposal.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await db.commit()

    resp = await client.post(f"/api/v1/agent/proposals/{proposal_id}/commit")
    assert resp.status_code == 422
    assert "expired" in resp.text.lower()


# --- P5 distribute proposal lifecycle ---------------------------------------


async def _make_transaction(client, account_id: str, *, amount: float = 60000) -> str:
    """Create a real expense transaction we can distribute."""
    resp = await client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "merchant_name": "Apple Store",
            "amount": amount,
            "transaction_type": "expense",
            "payment_method": "card",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


@pytest.mark.asyncio
async def test_propose_distribute_persists_agent_proposal(auth_client) -> None:
    from sqlalchemy import select

    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.agent_proposal import AgentProposal
    from app.models.chat import ChatSession

    client, user_dict = auth_client
    account_id = await _make_account(client)
    txn_id = await _make_transaction(client, account_id, amount=60000)
    user_id = uuid.UUID(user_dict["id"])

    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_distribute_transaction",
            {"transaction_id": txn_id, "months": 6},
            session=db,
            user_id=user_id,
            session_id=chat.id,
        )
        assert result["ok"] is True, result
        assert result["kind"] == "distribute"
        proposal = (
            await db.execute(
                select(AgentProposal).where(AgentProposal.id == uuid.UUID(result["proposal_id"]))
            )
        ).scalar_one_or_none()
        assert proposal is not None
        assert proposal.kind == "distribute"
        assert proposal.payload["transaction_id"] == txn_id
        assert proposal.payload["months"] == 6
        assert len(proposal.payload["schedule"]) == 6


@pytest.mark.asyncio
async def test_commit_distribute_creates_allocations(auth_client) -> None:
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession

    client, user_dict = auth_client
    account_id = await _make_account(client)
    txn_id = await _make_transaction(client, account_id, amount=60000)
    user_id = uuid.UUID(user_dict["id"])

    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_distribute_transaction",
            {"transaction_id": txn_id, "months": 6},
            session=db,
            user_id=user_id,
            session_id=chat.id,
        )
        await db.commit()
        proposal_id = result["proposal_id"]

    resp = await client.post(f"/api/v1/agent/proposals/{proposal_id}/commit")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["proposal"]["status"] == "committed"
    # Distribution allocations show up on the source transaction.
    txn = (await client.get(f"/api/v1/transactions/{txn_id}")).json()
    assert txn["distribution"] is not None
    assert txn["distribution"]["months"] == 6


@pytest.mark.asyncio
async def test_propose_distribute_rejects_foreign_transaction(auth_client, make_user) -> None:
    """Cannot distribute a transaction the user doesn't own."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession

    client_a, user_a = auth_client
    account_a = await _make_account(client_a)
    txn_a_id = await _make_transaction(client_a, account_a)

    token_b, user_b = await make_user()
    client_a.headers["Authorization"] = f"Bearer {token_b}"
    # User B has no account yet — make one so the agent has a session.
    await client_a.post(
        "/api/v1/accounts",
        json={"name": "B Main", "account_type": "bank", "balance": 0},
    )
    user_b_id = uuid.UUID(user_b["id"])
    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_b_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_distribute_transaction",
            {"transaction_id": txn_a_id, "months": 4},
            session=db,
            user_id=user_b_id,
            session_id=chat.id,
        )
    assert result["ok"] is False
    assert "not found" in result["error"].lower()


@pytest.mark.asyncio
async def test_workspace_update_sse_alongside_card_proposal(auth_client, monkeypatch) -> None:
    """The agent emits workspace.update alongside card.proposal so the
    right-pane mirror gets the same data without subscribing to the chat
    event stream specifically."""
    from app.agent import groq_client

    client, _ = auth_client
    account_id = await _make_account(client)
    txn_id = await _make_transaction(client, account_id, amount=60000)

    # Script the planner: round 1 calls propose_distribute_transaction,
    # round 2 emits the final envelope with that proposal_id.
    state = {"last_proposal_id": ""}

    async def fake_complete_json(messages, *, system, model, temperature=0.0, fallback_model=None):
        # Round 1 — no tool results yet → call the tool.
        last_msg = messages[-1]["content"] if messages else ""
        if "tool_results" not in last_msg:
            return json.dumps(
                {
                    "thought": "draft a distribution",
                    "tools": [
                        {
                            "name": "propose_distribute_transaction",
                            "args": {
                                "transaction_id": txn_id,
                                "months": 6,
                            },
                        }
                    ],
                    "proposal": None,
                    "step_summary": "Drafting distribution",
                    "final": False,
                }
            )
        # Round 2 — extract the proposal_id from the prior tool result.
        parsed = json.loads(last_msg)
        proposal_id = parsed["tool_results"][0]["result"]["proposal_id"]
        payload = parsed["tool_results"][0]["result"]["payload"]
        state["last_proposal_id"] = proposal_id
        return json.dumps(
            {
                "thought": "surface the card",
                "tools": [],
                "proposal": {
                    "kind": "distribute",
                    "payload": {**payload, "proposal_id": proposal_id},
                },
                "step_summary": "",
                "final": True,
            }
        )

    monkeypatch.setattr(groq_client, "complete_json", fake_complete_json)

    async with client.stream(
        "POST",
        "/api/v1/agent/messages",
        json={"content": "spread my Apple Store purchase over 6 months"},
    ) as resp:
        events: list[tuple[str, dict]] = []
        buf = ""
        async for chunk in resp.aiter_text():
            buf += chunk
            while "\n\n" in buf:
                raw, buf = buf.split("\n\n", 1)
                name = ""
                data = ""
                for line in raw.splitlines():
                    if line.startswith("event:"):
                        name = line.removeprefix("event:").strip()
                    elif line.startswith("data:"):
                        data += line.removeprefix("data:").strip()
                if data:
                    events.append((name, json.loads(data)))

    names = [n for n, _ in events]
    assert "card.proposal" in names
    assert "workspace.update" in names
    card = next(d for n, d in events if n == "card.proposal")
    workspace = next(d for n, d in events if n == "workspace.update")
    # Both events carry the same proposal id.
    assert card["proposal_id"] == workspace["proposal_id"]
    assert card["kind"] == "distribute"


# --- propose_create_transaction (ad-hoc add) --------------------------------


@pytest.mark.asyncio
async def test_propose_create_transaction_persists_proposal(auth_client) -> None:
    from sqlalchemy import select

    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.agent_proposal import AgentProposal
    from app.models.chat import ChatSession

    client, user_dict = auth_client
    await _make_account(client)
    user_id = uuid.UUID(user_dict["id"])

    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_create_transaction",
            {
                "merchant": "Vinod's Wedding Gift",
                "amount": 6000,
                "transaction_type": "expense",
                "category": "Gifts",
            },
            session=db,
            user_id=user_id,
            session_id=chat.id,
        )
        assert result["ok"] is True
        assert result["kind"] == "transaction"
        proposal = (
            await db.execute(
                select(AgentProposal).where(AgentProposal.id == uuid.UUID(result["proposal_id"]))
            )
        ).scalar_one()
        assert proposal.kind == "transaction"
        assert proposal.payload["merchant_name"] == "Vinod's Wedding Gift"
        assert proposal.payload["amount"] == "6000.00"
        assert proposal.payload["transaction_type"] == "expense"


@pytest.mark.asyncio
async def test_commit_transaction_proposal_creates_real_txn(auth_client) -> None:
    """Commit dispatches into transaction_service.create_transaction. The
    created transaction shows up in /api/v1/transactions immediately."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession

    client, user_dict = auth_client
    await _make_account(client)
    user_id = uuid.UUID(user_dict["id"])

    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_create_transaction",
            {
                "merchant": "Vinod's Wedding Gift",
                "amount": 6000,
                "transaction_type": "expense",
            },
            session=db,
            user_id=user_id,
            session_id=chat.id,
        )
        await db.commit()
        proposal_id = result["proposal_id"]

    resp = await client.post(
        f"/api/v1/agent/proposals/{proposal_id}/commit",
        json={"edits": {"amount": "6500.00"}},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["proposal"]["status"] == "committed"
    assert body["proposal"]["result_id"]
    # The user's edit (6000 → 6500) was respected.
    assert float(body["resource"]["amount"]) == 6500
    # The transaction lands in the regular list.
    listed = (await client.get("/api/v1/transactions")).json()
    flat = [t for g in listed["groups"] for t in g["transactions"]]
    assert any(t["merchant_name"] == "Vinod's Wedding Gift" for t in flat)


# --- P9 recent actions + expiry ---------------------------------------------


@pytest.mark.asyncio
async def test_recent_actions_lists_only_committed(auth_client) -> None:
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession

    client, user_dict = auth_client
    await _make_account(client)  # proposals need an active account
    user_id = uuid.UUID(user_dict["id"])

    # Build two recurring proposals; commit one, cancel one.
    proposal_ids: list[str] = []
    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        for merchant in ("Saved", "Cancelled"):
            r = await dispatch(
                "propose_create_recurring",
                {
                    "merchant": merchant,
                    "amount": 100,
                    "frequency": "monthly",
                },
                session=db,
                user_id=user_id,
                session_id=chat.id,
            )
            proposal_ids.append(r["proposal_id"])
        await db.commit()

    # Commit one, cancel the other.
    assert (
        await client.post(f"/api/v1/agent/proposals/{proposal_ids[0]}/commit")
    ).status_code == 200
    assert (
        await client.post(f"/api/v1/agent/proposals/{proposal_ids[1]}/cancel")
    ).status_code == 200

    resp = await client.get("/api/v1/agent/actions/recent")
    assert resp.status_code == 200, resp.text
    actions = resp.json()
    assert len(actions) == 1
    assert actions[0]["kind"] == "recurring"
    assert actions[0]["payload"]["merchant_name"] == "Saved"


@pytest.mark.asyncio
async def test_expire_stale_proposals_flips_status(auth_client) -> None:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.agent_proposal import AgentProposal
    from app.models.chat import ChatSession
    from app.services import agent_service

    client, user_dict = auth_client
    await _make_account(client)  # proposals need an active account
    user_id = uuid.UUID(user_dict["id"])

    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_create_recurring",
            {"merchant": "Stale", "amount": 50, "frequency": "monthly"},
            session=db,
            user_id=user_id,
            session_id=chat.id,
        )
        proposal_id = uuid.UUID(result["proposal_id"])
        # Push expires_at into the past.
        proposal = (
            await db.execute(select(AgentProposal).where(AgentProposal.id == proposal_id))
        ).scalar_one()
        proposal.expires_at = datetime.now(UTC) - timedelta(hours=1)
        await db.commit()

    async with async_session_factory() as db:
        count = await agent_service.expire_stale_proposals(db)
        assert count == 1
        # Confirm DB state.
        proposal = (
            await db.execute(select(AgentProposal).where(AgentProposal.id == proposal_id))
        ).scalar_one()
        assert proposal.status == "expired"


# --- P6 audit (batch pause/cancel) ------------------------------------------


async def _make_recurring(client, account_id: str, *, merchant: str = "Netflix") -> str:
    resp = await client.post(
        "/api/v1/recurring",
        json={
            "account_id": account_id,
            "merchant_name": merchant,
            "amount": 200,
            "transaction_type": "expense",
            "payment_method": "card",
            "frequency": "monthly",
            "interval": 1,
            "start_date": "2026-06-01",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


@pytest.mark.asyncio
async def test_propose_pause_recurring_persists_proposal(auth_client) -> None:
    from sqlalchemy import select

    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.agent_proposal import AgentProposal
    from app.models.chat import ChatSession

    client, user_dict = auth_client
    account_id = await _make_account(client)
    rule_id_1 = await _make_recurring(client, account_id, merchant="Netflix")
    rule_id_2 = await _make_recurring(client, account_id, merchant="Spotify")
    user_id = uuid.UUID(user_dict["id"])

    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_pause_recurring",
            {"recurring_ids": [rule_id_1, rule_id_2]},
            session=db,
            user_id=user_id,
            session_id=chat.id,
        )
        assert result["ok"] is True
        assert result["kind"] == "audit"
        proposal = (
            await db.execute(
                select(AgentProposal).where(AgentProposal.id == uuid.UUID(result["proposal_id"]))
            )
        ).scalar_one()
        assert proposal.payload["action"] == "pause"
        assert len(proposal.payload["items"]) == 2


@pytest.mark.asyncio
async def test_commit_audit_pause_flips_is_active(auth_client) -> None:
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession

    client, user_dict = auth_client
    account_id = await _make_account(client)
    rule_id = await _make_recurring(client, account_id, merchant="Disney+")
    user_id = uuid.UUID(user_dict["id"])

    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_pause_recurring",
            {"recurring_ids": [rule_id]},
            session=db,
            user_id=user_id,
            session_id=chat.id,
        )
        await db.commit()
        proposal_id = result["proposal_id"]

    resp = await client.post(f"/api/v1/agent/proposals/{proposal_id}/commit")
    assert resp.status_code == 200, resp.text
    assert resp.json()["proposal"]["status"] == "committed"
    listed = (await client.get("/api/v1/recurring")).json()
    rule = next(r for r in listed if r["id"] == rule_id)
    assert rule["is_active"] is False


@pytest.mark.asyncio
async def test_commit_audit_cancel_deletes_rule(auth_client) -> None:
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession

    client, user_dict = auth_client
    account_id = await _make_account(client)
    rule_id = await _make_recurring(client, account_id, merchant="Gym")
    user_id = uuid.UUID(user_dict["id"])

    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_cancel_recurring",
            {"recurring_ids": [rule_id]},
            session=db,
            user_id=user_id,
            session_id=chat.id,
        )
        await db.commit()
        proposal_id = result["proposal_id"]

    resp = await client.post(f"/api/v1/agent/proposals/{proposal_id}/commit")
    assert resp.status_code == 200
    listed = (await client.get("/api/v1/recurring")).json()
    assert all(r["id"] != rule_id for r in listed)


@pytest.mark.asyncio
async def test_audit_drops_foreign_recurring_ids(auth_client, make_user) -> None:
    """Mixed-ownership ids: the foreign ids drop silently; only owned ids
    land in the payload. This keeps the user's edits 'just unchecked'
    semantics intact even if the agent over-includes."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession

    client_a, user_a = auth_client
    account_a = await _make_account(client_a)
    rule_a = await _make_recurring(client_a, account_a, merchant="Owned")

    token_b, user_b = await make_user()
    # Swap to B's token to create B's rule.
    client_a.headers["Authorization"] = f"Bearer {token_b}"
    account_b = await _make_account(client_a)
    rule_b_owned_by_b = await _make_recurring(client_a, account_b, merchant="B-Owned")

    # Now run the propose tool AS user_b — passing both ids. Only the owned
    # one should land in the payload.
    user_b_id = uuid.UUID(user_b["id"])
    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_b_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_pause_recurring",
            {"recurring_ids": [rule_a, rule_b_owned_by_b]},
            session=db,
            user_id=user_b_id,
            session_id=chat.id,
        )
    assert result["ok"] is True
    assert result["payload"]["recurring_ids"] == [rule_b_owned_by_b]


@pytest.mark.asyncio
async def test_tool_result_sse_includes_data(auth_client, monkeypatch) -> None:
    """When the planner emits a real tool call, the SSE tool.result event
    carries the tool's full payload under `data` so the frontend can render
    a ChartCard inline without re-fetching."""
    from app.agent import groq_client

    client, _ = auth_client

    # Force the planner to run list_transactions once then stop. Stub
    # complete_json so the test doesn't need a real GROQ_API_KEY.
    envelopes = iter(
        [
            json.dumps(
                {
                    "thought": "list a few txns",
                    "tools": [{"name": "list_transactions", "args": {"limit": 5}}],
                    "proposal": None,
                    "step_summary": "Loading transactions",
                    "final": False,
                }
            ),
            json.dumps(
                {
                    "thought": "all done",
                    "tools": [],
                    "proposal": None,
                    "step_summary": "",
                    "final": True,
                }
            ),
        ]
    )

    async def fake_complete_json(
        _messages, *, system, model, temperature=0.0, fallback_model=None
    ):
        return next(envelopes)

    monkeypatch.setattr(groq_client, "complete_json", fake_complete_json)

    async with client.stream(
        "POST",
        "/api/v1/agent/messages",
        json={"content": "show me my recent txns"},
    ) as resp:
        assert resp.status_code == 200
        events: list[tuple[str, dict]] = []
        buf = ""
        async for chunk in resp.aiter_text():
            buf += chunk
            while "\n\n" in buf:
                raw, buf = buf.split("\n\n", 1)
                name = ""
                data = ""
                for line in raw.splitlines():
                    if line.startswith("event:"):
                        name = line.removeprefix("event:").strip()
                    elif line.startswith("data:"):
                        data += line.removeprefix("data:").strip()
                if data:
                    events.append((name, json.loads(data)))

    tool_results = [d for n, d in events if n == "tool.result"]
    assert len(tool_results) >= 1
    first = tool_results[0]
    assert first["ok"] is True
    # The data field carries the tool's full payload (minus ok/summary).
    assert "data" in first
    assert "items" in first["data"]
    assert "count" in first["data"]


@pytest.mark.asyncio
async def test_commit_foreign_proposal_returns_404(auth_client, make_user) -> None:
    """A second user cannot commit user_1's proposal — 404."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession

    client_a, user_a = auth_client
    await _make_account(client_a)
    user_a_id = uuid.UUID(user_a["id"])
    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_a_id, kind="agent")
        db.add(chat)
        await db.flush()
        result = await dispatch(
            "propose_create_recurring",
            {"merchant": "Foreign", "amount": 30, "frequency": "monthly"},
            session=db,
            user_id=user_a_id,
            session_id=chat.id,
        )
        await db.commit()
        proposal_id = result["proposal_id"]

    # User B with their own token.
    token_b, _ = await make_user()
    client_a.headers["Authorization"] = f"Bearer {token_b}"
    resp = await client_a.post(f"/api/v1/agent/proposals/{proposal_id}/commit")
    assert resp.status_code == 404


# --- New read tools: analytics depth + reach --------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,args,expected_key",
    [
        ("monthly_summary", {"month": "2026-06"}, "net"),
        ("budget_contributions", {"month": "2026-06"}, "items"),
        ("list_categories", {}, "items"),
        ("list_insights", {}, "items"),
        ("list_budgets", {"month": "2026-06"}, "items"),
        (
            "category_breakdown",
            {
                "start_date": "2026-06-01",
                "end_date": "2026-06-30",
                "compare_to_previous": True,
            },
            "previous_total",
        ),
        ("prepare_export", {"format": "csv"}, "export"),
        ("prepare_export", {"format": "pdf", "month": "2026-06"}, "export"),
    ],
)
async def test_dispatch_new_reads_empty_user_returns_ok(
    auth_client, name, args, expected_key
) -> None:
    """Every new read tool on an empty user → {ok: True} with its key and a
    non-empty summary. Covers registration + args schema + handler wiring."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory

    _, user_dict = auth_client
    async with async_session_factory() as db:
        result = await dispatch(name, args, session=db, user_id=uuid.UUID(user_dict["id"]))
    assert result["ok"] is True, f"{name} failed: {result}"
    assert expected_key in result, f"{name} missing {expected_key}: {result}"
    assert isinstance(result["summary"], str) and result["summary"]


@pytest.mark.asyncio
async def test_month_arg_rejects_bad_format(auth_client) -> None:
    """The YYYY-MM pattern is enforced at the args layer, so a bad month
    comes back as a validation error the planner can read — not a 500."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory

    _, user_dict = auth_client
    async with async_session_factory() as db:
        result = await dispatch(
            "monthly_summary",
            {"month": "June 2026"},
            session=db,
            user_id=uuid.UUID(user_dict["id"]),
        )
    assert result["ok"] is False
    assert "validation" in result["error"].lower()


@pytest.mark.asyncio
async def test_list_transactions_category_filter_applies_in_sql(
    auth_client,
) -> None:
    """A category filter must narrow the result set, not just the page.

    Regression guard: the filter used to run post-hoc over one page of
    results, so a matching transaction outside that page vanished.
    """
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory

    client, user_dict = auth_client
    account_id = await _make_account(client)
    categories = (await client.get("/api/v1/categories")).json()
    target = categories[0]

    # One categorised transaction, plus noise that must not come back.
    for merchant, category_id in (
        ("Categorised Co", target["id"]),
        ("Uncategorised Co", None),
        ("Other Co", None),
    ):
        payload = {
            "account_id": account_id,
            "merchant_name": merchant,
            "amount": 100,
            "transaction_type": "expense",
            "payment_method": "card",
        }
        if category_id:
            payload["category_id"] = category_id
        resp = await client.post("/api/v1/transactions", json=payload)
        assert resp.status_code == 201, resp.text

    async with async_session_factory() as db:
        result = await dispatch(
            "list_transactions",
            {"category": target["name"], "limit": 50},
            session=db,
            user_id=uuid.UUID(user_dict["id"]),
        )
    assert result["ok"] is True, result
    assert result["count"] == 1, result
    assert result["items"][0]["merchant"] == "Categorised Co"


@pytest.mark.asyncio
async def test_unresolvable_category_returns_actionable_error(
    auth_client,
) -> None:
    """An unknown category name must not silently widen to 'everything' —
    it returns an error naming the tool that fixes it."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory

    _, user_dict = auth_client
    async with async_session_factory() as db:
        result = await dispatch(
            "list_transactions",
            {"category": "not-a-real-category"},
            session=db,
            user_id=uuid.UUID(user_dict["id"]),
        )
    assert result["ok"] is False
    assert "list_categories" in result["error"]


@pytest.mark.asyncio
async def test_get_transaction_on_distributed_txn_succeeds(auth_client) -> None:
    """Regression: get_transaction read a `per_month` field that doesn't
    exist on the distribution response, so it raised on exactly the
    transactions the distribute flow cares about."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory

    client, user_dict = auth_client
    account_id = await _make_account(client)
    txn_id = await _make_transaction(client, account_id, amount=60000)
    resp = await client.put(
        f"/api/v1/transactions/{txn_id}/distribution",
        json={"start_month": "2026-06-01", "months": 6},
    )
    assert resp.status_code == 200, resp.text

    async with async_session_factory() as db:
        result = await dispatch(
            "get_transaction",
            {"transaction_id": txn_id},
            session=db,
            user_id=uuid.UUID(user_dict["id"]),
        )
    assert result["ok"] is True, result
    dist = result["transaction"]["distribution"]
    assert dist is not None
    assert dist["months"] == 6
    assert dist["per_month"] is not None


@pytest.mark.asyncio
async def test_category_breakdown_comparison_reports_deltas(auth_client) -> None:
    """compare_to_previous attaches per-category deltas against the
    immediately preceding window of the same length."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory

    client, user_dict = auth_client
    account_id = await _make_account(client)
    categories = (await client.get("/api/v1/categories")).json()
    target = categories[0]

    for occurred, amount in (("2026-05-10", 100), ("2026-06-10", 250)):
        resp = await client.post(
            "/api/v1/transactions",
            json={
                "account_id": account_id,
                "category_id": target["id"],
                "merchant_name": "Delta Co",
                "amount": amount,
                "transaction_type": "expense",
                "payment_method": "card",
                "occurred_at": f"{occurred}T10:00:00Z",
            },
        )
        assert resp.status_code == 201, resp.text

    async with async_session_factory() as db:
        result = await dispatch(
            "category_breakdown",
            {
                "start_date": "2026-06-01",
                "end_date": "2026-06-30",
                "compare_to_previous": True,
            },
            session=db,
            user_id=uuid.UUID(user_dict["id"]),
        )
    assert result["ok"] is True, result
    # June is a one-month window, so the comparison window is all of May,
    # which contains the 100 spent on 05-10.
    assert result["total"] == 250
    assert result["previous_start_date"] == "2026-05-01"
    assert result["previous_end_date"] == "2026-05-31"
    assert result["previous_total"] == 100
    assert result["total_delta"] == 150
    item = next(i for i in result["items"] if i["category"] == target["name"])
    assert item["previous_amount"] == 100
    assert item["delta"] == 150


# --- New write tools: edit / undo / budget ----------------------------------


async def _agent_session(user_id: uuid.UUID):
    """Create an agent chat session and return its id (committed)."""
    from app.core.database import async_session_factory
    from app.models.chat import ChatSession

    async with async_session_factory() as db:
        chat = ChatSession(user_id=user_id, kind="agent")
        db.add(chat)
        await db.flush()
        chat_id = chat.id
        await db.commit()
    return chat_id


async def _propose(user_id: uuid.UUID, session_id, name: str, args: dict):
    """Dispatch a propose_* tool and commit the proposal row."""
    from app.agent.tool_registry import dispatch
    from app.core.database import async_session_factory

    async with async_session_factory() as db:
        result = await dispatch(name, args, session=db, user_id=user_id, session_id=session_id)
        await db.commit()
    return result


@pytest.mark.asyncio
async def test_propose_and_commit_transaction_update(auth_client) -> None:
    """op='update' patches only the fields the planner named."""
    client, user_dict = auth_client
    account_id = await _make_account(client)
    txn_id = await _make_transaction(client, account_id, amount=500)
    user_id = uuid.UUID(user_dict["id"])
    session_id = await _agent_session(user_id)

    result = await _propose(
        user_id,
        session_id,
        "propose_update_transaction",
        {"transaction_id": txn_id, "amount": 750},
    )
    assert result["ok"] is True, result
    assert result["payload"]["op"] == "update"
    assert result["payload"]["changed_fields"] == ["amount"]
    assert result["payload"]["previous"]["amount"] == "500.00"

    resp = await client.post(f"/api/v1/agent/proposals/{result['proposal_id']}/commit")
    assert resp.status_code == 200, resp.text
    txn = (await client.get(f"/api/v1/transactions/{txn_id}")).json()
    assert float(txn["amount"]) == 750.0
    # Merchant was never named, so it must survive untouched.
    assert txn["merchant_name"] == "Apple Store"


@pytest.mark.asyncio
async def test_propose_update_transaction_requires_a_field(auth_client) -> None:
    """A no-op edit is a planner mistake, not a proposal."""
    client, user_dict = auth_client
    account_id = await _make_account(client)
    txn_id = await _make_transaction(client, account_id)
    user_id = uuid.UUID(user_dict["id"])
    session_id = await _agent_session(user_id)

    result = await _propose(
        user_id,
        session_id,
        "propose_update_transaction",
        {"transaction_id": txn_id},
    )
    assert result["ok"] is False
    assert "no fields to update" in result["error"].lower()


@pytest.mark.asyncio
async def test_propose_and_commit_transaction_delete(auth_client) -> None:
    client, user_dict = auth_client
    account_id = await _make_account(client)
    txn_id = await _make_transaction(client, account_id, amount=300)
    user_id = uuid.UUID(user_dict["id"])
    session_id = await _agent_session(user_id)

    result = await _propose(
        user_id,
        session_id,
        "propose_delete_transaction",
        {"transaction_id": txn_id},
    )
    assert result["ok"] is True, result
    assert result["payload"]["op"] == "delete"

    resp = await client.post(f"/api/v1/agent/proposals/{result['proposal_id']}/commit")
    assert resp.status_code == 200, resp.text
    assert (await client.get(f"/api/v1/transactions/{txn_id}")).status_code == 404


@pytest.mark.asyncio
async def test_propose_update_transaction_rejects_foreign_txn(auth_client, make_user) -> None:
    client_a, _user_a = auth_client
    account_a = await _make_account(client_a)
    txn_a_id = await _make_transaction(client_a, account_a)

    _token_b, user_b = await make_user()
    user_b_id = uuid.UUID(user_b["id"])
    session_id = await _agent_session(user_b_id)

    result = await _propose(
        user_b_id,
        session_id,
        "propose_update_transaction",
        {"transaction_id": txn_a_id, "amount": 1},
    )
    assert result["ok"] is False
    assert "not found" in result["error"].lower()


@pytest.mark.asyncio
async def test_propose_and_commit_recurring_update(auth_client) -> None:
    """A rent hike: the rule keeps running with new terms."""
    client, user_dict = auth_client
    await _make_account(client)
    user_id = uuid.UUID(user_dict["id"])
    session_id = await _agent_session(user_id)

    created = await _propose(
        user_id,
        session_id,
        "propose_create_recurring",
        {"merchant": "Landlord", "amount": 28000, "frequency": "monthly"},
    )
    resp = await client.post(f"/api/v1/agent/proposals/{created['proposal_id']}/commit")
    assert resp.status_code == 200, resp.text
    rule_id = resp.json()["resource"]["id"]

    updated = await _propose(
        user_id,
        session_id,
        "propose_update_recurring",
        {"recurring_id": rule_id, "amount": 31000},
    )
    assert updated["ok"] is True, updated
    assert updated["payload"]["op"] == "update"
    assert updated["payload"]["previous"]["amount"] == "28000.00"

    resp = await client.post(f"/api/v1/agent/proposals/{updated['proposal_id']}/commit")
    assert resp.status_code == 200, resp.text
    rules = (await client.get("/api/v1/recurring")).json()
    rule = next(r for r in rules if r["id"] == rule_id)
    assert float(rule["amount"]) == 31000.0
    assert rule["is_active"] is True


@pytest.mark.asyncio
async def test_propose_and_commit_clear_distribution(auth_client) -> None:
    """The undo path: a distributed transaction snaps back to one month."""
    client, user_dict = auth_client
    account_id = await _make_account(client)
    txn_id = await _make_transaction(client, account_id, amount=60000)
    user_id = uuid.UUID(user_dict["id"])
    session_id = await _agent_session(user_id)

    spread = await _propose(
        user_id,
        session_id,
        "propose_distribute_transaction",
        {"transaction_id": txn_id, "months": 6},
    )
    resp = await client.post(f"/api/v1/agent/proposals/{spread['proposal_id']}/commit")
    assert resp.status_code == 200, resp.text

    cleared = await _propose(
        user_id,
        session_id,
        "propose_clear_distribution",
        {"transaction_id": txn_id},
    )
    assert cleared["ok"] is True, cleared
    assert cleared["payload"]["op"] == "clear"
    assert cleared["payload"]["months"] == 6

    resp = await client.post(f"/api/v1/agent/proposals/{cleared['proposal_id']}/commit")
    assert resp.status_code == 200, resp.text
    txn = (await client.get(f"/api/v1/transactions/{txn_id}")).json()
    assert txn["distribution"] is None


@pytest.mark.asyncio
async def test_propose_clear_distribution_on_undistributed_txn(
    auth_client,
) -> None:
    client, user_dict = auth_client
    account_id = await _make_account(client)
    txn_id = await _make_transaction(client, account_id)
    user_id = uuid.UUID(user_dict["id"])
    session_id = await _agent_session(user_id)

    result = await _propose(
        user_id,
        session_id,
        "propose_clear_distribution",
        {"transaction_id": txn_id},
    )
    assert result["ok"] is False
    assert "not distributed" in result["error"].lower()


@pytest.mark.asyncio
async def test_propose_and_commit_budget(auth_client) -> None:
    """kind='budget' now commits — it used to be a dead enum value that
    raised 'Unsupported proposal kind'."""
    client, user_dict = auth_client
    await _make_account(client)
    categories = (await client.get("/api/v1/categories")).json()
    target = categories[0]
    user_id = uuid.UUID(user_dict["id"])
    session_id = await _agent_session(user_id)

    result = await _propose(
        user_id,
        session_id,
        "propose_create_budget",
        {"category": target["name"], "amount": 8000},
    )
    assert result["ok"] is True, result
    assert result["kind"] == "budget"
    assert result["payload"]["category_id"] == target["id"]

    resp = await client.post(f"/api/v1/agent/proposals/{result['proposal_id']}/commit")
    assert resp.status_code == 200, resp.text
    assert resp.json()["proposal"]["status"] == "committed"
    overview = (await client.get("/api/v1/budgets/overview")).json()
    assert any(float(b["allocated"]) == 8000.0 for b in overview["budgets"]), overview


@pytest.mark.asyncio
async def test_propose_budget_rejects_duplicate_category(auth_client) -> None:
    """A second active budget on the same category would stack two bars —
    the tool refuses and says so."""
    client, user_dict = auth_client
    await _make_account(client)
    categories = (await client.get("/api/v1/categories")).json()
    target = categories[0]
    user_id = uuid.UUID(user_dict["id"])
    session_id = await _agent_session(user_id)

    first = await _propose(
        user_id,
        session_id,
        "propose_create_budget",
        {"category": target["name"], "amount": 8000},
    )
    resp = await client.post(f"/api/v1/agent/proposals/{first['proposal_id']}/commit")
    assert resp.status_code == 200, resp.text

    second = await _propose(
        user_id,
        session_id,
        "propose_create_budget",
        {"category": target["name"], "amount": 9000},
    )
    assert second["ok"] is False
    assert "already exists" in second["error"].lower()


@pytest.mark.asyncio
async def test_propose_budget_unknown_category_is_actionable(auth_client) -> None:
    client, user_dict = auth_client
    await _make_account(client)
    user_id = uuid.UUID(user_dict["id"])
    session_id = await _agent_session(user_id)

    result = await _propose(
        user_id,
        session_id,
        "propose_create_budget",
        {"category": "definitely-not-a-category", "amount": 100},
    )
    assert result["ok"] is False
    assert "list_categories" in result["error"]


@pytest.mark.asyncio
async def test_planner_native_tool_call_runs_as_tool_round(monkeypatch) -> None:
    """gpt-oss sometimes answers JSON mode with a native tool call (Groq 400
    tool_use_failed). The call is still what the planner meant, so it runs
    as a one-tool round instead of failing the turn."""
    from app.agent import groq_client
    from app.services import agent_service

    calls = iter(
        [
            groq_client.GroqToolCallError("400", "tool_list_transactions", {"month": "2026-10"}),
            groq_client.GroqToolCallError("400", "tool:list_transactions", {}),
            groq_client.GroqToolCallError("400", "no_such_tool", {}),
            json.dumps({"thought": "", "tools": [], "step_summary": "", "final": True}),
        ]
    )

    async def fake_complete_json(
        _messages, *, system, model, temperature=0.0, fallback_model=None
    ):
        nxt = next(calls)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt

    monkeypatch.setattr(groq_client, "complete_json", fake_complete_json)

    first = await agent_service._planning_round("sys", [], [])
    assert first.final is False
    assert [(t.name, t.args) for t in first.tools] == [("list_transactions", {"month": "2026-10"})]
    colon = await agent_service._planning_round("sys", [], [])
    assert [t.name for t in colon.tools] == ["list_transactions"]

    # An unknown native call re-prompts; the next valid envelope wins.
    second = await agent_service._planning_round("sys", [], [])
    assert second.final is True


@pytest.mark.asyncio
async def test_proposal_survives_reply_stream_failure(auth_client, monkeypatch) -> None:
    """A rate-limited reply after the card was shown must not roll back
    the proposal: the turn finishes with a stock reply and Save works."""
    from sqlalchemy import select

    from app.agent import groq_client
    from app.core.database import async_session_factory
    from app.models.agent_proposal import AgentProposal

    client, _ = auth_client
    account_id = await _make_account(client)
    txn_id = await _make_transaction(client, account_id, amount=60000)

    async def fake_complete_json(messages, *, system, model, temperature=0.0, fallback_model=None):
        last_msg = messages[-1]["content"] if messages else ""
        if "tool_results" not in last_msg:
            return json.dumps(
                {
                    "tools": [
                        {
                            "name": "propose_distribute_transaction",
                            "args": {"transaction_id": txn_id, "months": 6},
                        }
                    ],
                    "step_summary": "Drafting distribution",
                    "final": False,
                }
            )
        result = json.loads(last_msg)["tool_results"][0]["result"]
        return json.dumps(
            {
                "proposal": {
                    "kind": "distribute",
                    "payload": {**result["payload"], "proposal_id": result["proposal_id"]},
                },
                "final": True,
            }
        )

    seen_while_streaming: list[int] = []

    async def rate_limited_stream(*_args, **_kwargs):
        # The card is on screen by now, so its Save must already find the
        # row from another connection.
        async with async_session_factory() as db:
            rows = await db.execute(
                select(AgentProposal).where(AgentProposal.status == "proposed")
            )
            seen_while_streaming.append(len(rows.scalars().all()))
        raise groq_client.GroqError("groq stream rate-limited (per-minute)")
        yield ""  # pragma: no cover — makes this an async generator

    monkeypatch.setattr(groq_client, "complete_json", fake_complete_json)
    monkeypatch.setattr(groq_client, "stream_chat", rate_limited_stream)

    resp = await client.post("/api/v1/agent/messages", json={"content": "spread it over 6 months"})
    events: dict[str, dict] = {}
    for block in resp.text.split("\n\n"):
        lines = block.splitlines()
        name = next(
            (ln.removeprefix("event:").strip() for ln in lines if ln.startswith("event:")), ""
        )
        data = "".join(ln.removeprefix("data:").strip() for ln in lines if ln.startswith("data:"))
        if name and data:
            events[name] = json.loads(data)
    assert "error" not in events
    assert "done" in events
    proposal_id = events["card.proposal"]["proposal_id"]
    commit = await client.post(f"/api/v1/agent/proposals/{proposal_id}/commit")
    assert commit.status_code == 200, commit.text
    assert seen_while_streaming and seen_while_streaming[0] >= 1
