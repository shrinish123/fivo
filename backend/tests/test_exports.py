"""Tests for the exports router: CSV transactions + PDF monthly summary."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
import pytest_asyncio

from app.core.database import async_session_factory
from app.models.account import Account
from app.models.category import Category
from app.models.transaction import Transaction


async def _seed(user_id: uuid.UUID) -> None:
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
        cat = Category(user_id=user_id, name="Groceries", icon="🛒", color="#0f0")
        session.add_all([account, cat])
        await session.flush()

        mid = datetime(date.today().year, date.today().month, 15, 12, tzinfo=UTC)
        session.add_all(
            [
                Transaction(
                    user_id=user_id,
                    account_id=account.id,
                    category_id=cat.id,
                    amount=Decimal("123.45"),
                    transaction_type="expense",
                    merchant_name="Whole Foods",
                    payment_method="card",
                    status="completed",
                    occurred_at=mid,
                ),
                Transaction(
                    user_id=user_id,
                    account_id=account.id,
                    amount=Decimal("2500.00"),
                    transaction_type="income",
                    merchant_name="Paycheck",
                    payment_method="bank_transfer",
                    status="completed",
                    occurred_at=mid,
                ),
            ]
        )
        await session.commit()


@pytest_asyncio.fixture
async def seeded(auth_client):
    client, user = auth_client
    await _seed(uuid.UUID(user["id"]))
    return client, user


async def test_csv_requires_auth(client):
    resp = await client.get("/api/v1/exports/transactions.csv")
    assert resp.status_code in (401, 422)


async def test_transactions_csv(seeded):
    client, _ = seeded
    resp = await client.get("/api/v1/exports/transactions.csv")
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/csv")
    assert "attachment" in resp.headers["content-disposition"]
    assert resp.headers["content-disposition"].endswith('.csv"')

    rows = list(csv.reader(io.StringIO(resp.text)))
    assert rows[0] == [
        "occurred_at",
        "merchant",
        "amount",
        "type",
        "category",
        "payment_method",
        "status",
        "description",
    ]
    body_rows = rows[1:]
    assert len(body_rows) == 2
    merchants = {r[1] for r in body_rows}
    assert {"Whole Foods", "Paycheck"} <= merchants
    wf = next(r for r in body_rows if r[1] == "Whole Foods")
    assert wf[2] == "123.45"
    assert wf[3] == "expense"
    assert wf[4] == "Groceries"


async def test_csv_rejects_inverted_range(seeded):
    client, _ = seeded
    resp = await client.get(
        "/api/v1/exports/transactions.csv",
        params={"date_from": "2026-12-31", "date_to": "2026-01-01"},
    )
    assert resp.status_code == 422


async def test_csv_isolated_per_user(seeded, make_user):
    client_a, _ = seeded
    token_b, _ = await make_user()
    resp = await client_a.get(
        "/api/v1/exports/transactions.csv",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp.status_code == 200
    rows = list(csv.reader(io.StringIO(resp.text)))
    assert rows[0]  # header
    assert rows[1:] == []  # no transactions for user B


async def test_summary_pdf(seeded):
    pytest.importorskip("weasyprint")
    client, _ = seeded
    today = date.today()
    month = f"{today.year:04d}-{today.month:02d}"
    try:
        resp = await client.get("/api/v1/exports/summary.pdf", params={"month": month})
    except OSError:
        pytest.skip("WeasyPrint native libs not available locally")
    if resp.status_code == 503:
        pytest.skip("WeasyPrint native libs missing in this environment")

    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.headers["content-disposition"].endswith(f'"fivo-summary-{month}.pdf"')
    assert resp.content[:4] == b"%PDF"
    assert len(resp.content) > 500


def test_money_in_the_users_currency() -> None:
    from app.services.export_service import _fmt

    assert _fmt(1240, "INR") == "₹1,240.00"
    assert _fmt(-50.5, "USD") == "-$50.50"
    assert _fmt(10, "AED") == "AED 10.00"


def _render_summary(category_names: list[str], session=None) -> bytes:  # noqa: ANN001
    """The summary PDF for a month whose categories carry these names."""
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, patch

    from app.services import export_service

    summary = SimpleNamespace(income=1000.0, expense=250.0, net=750.0, transaction_count=3)
    items = [SimpleNamespace(category_name=n, amount=10.0, percentage=5.0) for n in category_names]

    async def run() -> bytes:
        with (
            patch.object(
                export_service.analytics_service, "monthly_summary", return_value=summary
            ),
            patch.object(
                export_service.analytics_service,
                "category_breakdown",
                return_value=SimpleNamespace(items=items),
            ),
            patch.object(
                export_service.analytics_service,
                "budget_vs_actual",
                return_value=SimpleNamespace(items=[]),
            ),
        ):
            return await export_service.monthly_summary_pdf(
                session or AsyncMock(), uuid.uuid4(), month="2026-12", currency="INR"
            )

    return asyncio.run(run())


def _fonts_in(pdf: bytes) -> set[str]:
    from pypdf import PdfReader

    page = PdfReader(io.BytesIO(pdf)).pages[0]
    fonts = page["/Resources"]["/Font"]
    return {str(fonts[k].get_object()["/BaseFont"]).split("+", 1)[-1] for k in fonts}


def test_summary_pdf_uses_the_bundled_font() -> None:
    """The PDF is set in the bundled cut of DejaVu Sans, whatever fonts the
    machine has, and the rupee sign is in it."""
    pytest.importorskip("weasyprint")
    try:
        pdf = _render_summary(["Food & Dining", "Café"])
    except OSError:
        pytest.skip("WeasyPrint native libs not available locally")
    from pypdf import PdfReader

    # WeasyPrint names an embedded font after its CSS family.
    assert _fonts_in(pdf) == {"Fivo-PDF-Sans", "Fivo-PDF-Sans-Bold"}, _fonts_in(pdf)
    text = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    assert "₹1,000.00" in text and "Café" in text


def test_summary_pdf_falls_back_for_other_scripts() -> None:
    """A category named in a script the bundled font lacks still renders,
    from a system font, rather than as empty boxes."""
    pytest.importorskip("weasyprint")
    try:
        pdf = _render_summary(["Ωmega"])
    except OSError:
        pytest.skip("WeasyPrint native libs not available locally")
    fonts = _fonts_in(pdf)
    assert any(not f.startswith("Fivo-PDF-Sans") for f in fonts), fonts


def test_summary_pdf_renders_off_the_event_loop() -> None:
    """WeasyPrint runs on its own thread, so the server keeps answering
    other requests while a PDF is being drawn."""
    pytest.importorskip("weasyprint")
    import threading
    from unittest.mock import patch

    import weasyprint

    threads: list[str] = []
    real = weasyprint.HTML.write_pdf

    def spy(self, *a, **k):  # noqa: ANN001, ANN002, ANN003
        threads.append(threading.current_thread().name)
        return real(self, *a, **k)

    with patch.object(weasyprint.HTML, "write_pdf", spy):
        try:
            _render_summary(["Food"])
        except OSError:
            pytest.skip("WeasyPrint native libs not available locally")
    assert threads and threads[0].startswith("pdf"), threads


async def test_csv_reads_plain_rows(seeded):
    """The CSV is one query of plain columns: no Transaction objects, so no
    follow-up loads of each row's category and allocations, which is what
    made a large history's export use a third of the server's memory."""
    from sqlalchemy import event

    from app.core.database import engine

    client, _ = seeded
    statements: list[str] = []

    def count(conn, cursor, statement, params, context, executemany):  # noqa: ANN001
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", count)
    try:
        resp = await client.get("/api/v1/exports/transactions.csv")
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", count)
    assert resp.status_code == 200
    rows = list(csv.reader(io.StringIO(resp.text)))
    assert {r[1] for r in rows[1:]} == {"Whole Foods", "Paycheck"}
    assert {r[4] for r in rows[1:]} == {"Groceries", ""}
    touched = [
        s
        for s in statements
        if "transaction_allocations" in s or s.lstrip().startswith("SELECT categories")
    ]
    assert touched == [], touched


async def test_pdf_renderer_warms_up_after_boot(monkeypatch) -> None:
    """Startup schedules one throwaway render on the PDF thread, after a
    delay, so the first real export isn't the one that loads WeasyPrint."""
    import asyncio

    from app.services import export_service

    rendered: list[str] = []
    monkeypatch.setattr(export_service, "WARM_AFTER_S", 0.01)
    monkeypatch.setattr(export_service, "_render_pdf", lambda html: rendered.append(html) or b"")
    export_service.warm_pdf_renderer()
    assert rendered == []  # not during startup itself
    for _ in range(100):
        await asyncio.sleep(0.02)
        if rendered:
            break
    assert len(rendered) == 1 and "Fivo PDF Sans" in rendered[0]


def test_pdf_gives_back_its_connection_before_rendering() -> None:
    """The request's transaction is committed (and its connection returned
    to the pool) before the export waits for the render thread."""
    pytest.importorskip("weasyprint")
    from unittest.mock import AsyncMock, patch

    import weasyprint

    order: list[str] = []
    session = AsyncMock()
    session.commit.side_effect = lambda: order.append("commit")
    real = weasyprint.HTML.write_pdf

    def spy(self, *a, **k):  # noqa: ANN001, ANN002, ANN003
        order.append("render")
        return real(self, *a, **k)

    with patch.object(weasyprint.HTML, "write_pdf", spy):
        try:
            _render_summary(["Food"], session=session)
        except OSError:
            pytest.skip("WeasyPrint native libs not available locally")
    assert order == ["commit", "render"], order


def test_pdf_queue_is_short(monkeypatch) -> None:
    """With the render thread's queue full, a further export is told to try
    again instead of waiting behind all of them."""
    from app.core.exceptions import AppException
    from app.services import export_service

    monkeypatch.setattr(export_service, "_pdf_waiting", export_service.PDF_QUEUE_LIMIT)
    with pytest.raises(AppException) as raised:
        _render_summary(["Food"])
    assert raised.value.status_code == 503


async def test_pdf_renderer_stops_at_shutdown(monkeypatch) -> None:
    """Shutdown cancels the pending warm-up and refuses new renders, so the
    process doesn't wait on PDF work while it exits."""
    from concurrent.futures import ThreadPoolExecutor

    from app.services import export_service

    executor = ThreadPoolExecutor(max_workers=1)
    monkeypatch.setattr(export_service, "_PDF_RENDERER", executor)
    monkeypatch.setattr(export_service, "WARM_AFTER_S", 3600.0)
    export_service.warm_pdf_renderer()
    timer = export_service._warm_timer
    assert timer is not None and not timer.cancelled()

    export_service.stop_pdf_renderer()
    assert timer.cancelled()
    with pytest.raises(RuntimeError):
        executor.submit(lambda: None)
