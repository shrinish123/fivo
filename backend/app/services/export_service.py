import asyncio
import calendar
import csv
import io
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from html import escape
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import local_time
from app.core.exceptions import AppException
from app.models.category import Category
from app.models.transaction import Transaction
from app.services import analytics_service

logger = logging.getLogger(__name__)


async def transactions_csv(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> str:
    # Plain columns, not ORM objects: a 25,000-row history loaded as
    # Transaction objects (plus their eagerly loaded category and
    # allocations) peaked at 150 MB, a third of the server's memory.
    stmt = (
        select(
            Transaction.occurred_at,
            Transaction.merchant_name,
            Transaction.amount,
            Transaction.transaction_type,
            Category.name.label("category"),
            Transaction.payment_method,
            Transaction.status,
            Transaction.description,
        )
        .outerjoin(Category, Transaction.category_id == Category.id)
        .where(Transaction.user_id == user_id)
        .order_by(Transaction.occurred_at.desc())
    )
    tz = await local_time.tz_of(session, user_id)
    stmt = stmt.where(*local_time.within_days(Transaction.occurred_at, tz, date_from, date_to))

    rows = (await session.execute(stmt)).all()

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "occurred_at",
            "merchant",
            "amount",
            "type",
            "category",
            "payment_method",
            "status",
            "description",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                row.occurred_at.isoformat(),
                row.merchant_name,
                f"{float(row.amount):.2f}",
                row.transaction_type,
                row.category or "",
                row.payment_method,
                row.status,
                (row.description or "").replace("\n", " "),
            ]
        )
    return out.getvalue()


# The PDF's font: DejaVu Sans cut down to Latin, punctuation and currency
# signs (app/assets/fonts, license alongside). WeasyPrint subsets every font
# it embeds, and doing that to the full 750 KB DejaVu took about 100 ms of
# CPU per export, more than the whole layout. Characters outside the cut
# (Devanagari, Greek, ...) fall back to the system fonts: the Dockerfile
# installs DejaVu and a Devanagari font for Hindi category names.
_FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
_FONT_FACES = "".join(
    f'@font-face {{{{ font-family: "Fivo PDF Sans"; font-weight: {weight}; '
    f'src: url("{(_FONTS / name).as_uri()}"); }}}}'
    for weight, name in (("normal", "FivoPdfSans-Regular.ttf"), ("bold", "FivoPdfSans-Bold.ttf"))
)

_SUMMARY_HTML = (
    """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Fivo monthly summary</title>
<style>
  @page {{ size: A4; margin: 18mm; }}
  """
    + _FONT_FACES
    + """
  body {{ font-family: "Fivo PDF Sans", "DejaVu Sans", sans-serif; color: #1a1a1a; }}
  h1 {{ font-size: 26px; margin: 0 0 6px 0; }}
  .sub {{ color: #6b6b6b; font-size: 12px; margin-bottom: 24px; }}
  .row {{ display: flex; gap: 16px; margin-bottom: 24px; }}
  .card {{ flex: 1; border: 1px solid #eee; border-radius: 12px; padding: 16px; }}
  .label {{ font-size: 10px; text-transform: uppercase; letter-spacing: 1px; color: #888; margin-bottom: 6px; }}
  .value {{ font-size: 22px; font-weight: 700; }}
  .positive {{ color: #1b8a3a; }}
  .negative {{ color: #b00020; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }}
  th, td {{ text-align: left; padding: 8px 6px; border-bottom: 1px solid #f0f0f0; }}
  th {{ color: #888; font-weight: 600; font-size: 10px; text-transform: uppercase; letter-spacing: 1px; }}
  td.amount {{ text-align: right; font-variant-numeric: tabular-nums; }}
  h2 {{ font-size: 14px; margin: 24px 0 10px 0; text-transform: uppercase; letter-spacing: 1px; color: #555; }}
</style></head><body>
<h1>Monthly Summary</h1>
<div class="sub">{month_label}</div>
<div class="row">
  <div class="card"><div class="label">Income</div><div class="value positive">{income}</div></div>
  <div class="card"><div class="label">Expense</div><div class="value negative">{expense}</div></div>
  <div class="card"><div class="label">Net</div><div class="value {net_class}">{net}</div></div>
</div>
<div class="sub">{txn_count} transactions in this window.</div>

<h2>Expense by category</h2>
<table>
  <thead><tr><th>Category</th><th>Amount</th><th>%</th></tr></thead>
  <tbody>{category_rows}</tbody>
</table>

<h2>Budgets</h2>
{budget_block}
</body></html>"""
)


_SYMBOLS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}


def _fmt(amount: float, currency: str = "USD") -> str:
    """₹1,240.00 / $1,240.00 / AED 1,240.00, in the user's currency."""
    symbol = _SYMBOLS.get(currency.upper())
    sign = "-" if amount < 0 else ""
    return (
        f"{sign}{symbol}{abs(amount):,.2f}" if symbol else f"{sign}{currency} {abs(amount):,.2f}"
    )


async def monthly_summary_pdf(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    month: str,
    currency: str = "USD",
) -> bytes:
    """Render the monthly summary as a PDF using WeasyPrint, amounts in
    the user's currency."""
    summary = await analytics_service.monthly_summary(session, user_id, month=month)

    year, m = int(month.split("-")[0]), int(month.split("-")[1])
    last_day = calendar.monthrange(year, m)[1]
    breakdown = await analytics_service.category_breakdown(
        session,
        user_id,
        date_from=date(year, m, 1),
        date_to=date(year, m, last_day),
        transaction_type="expense",
        limit=20,
    )
    budgets = await analytics_service.budget_vs_actual(session, user_id, month=month)

    cat_rows_html = (
        "".join(
            f"<tr><td>{escape(item.category_name)}</td>"
            f"<td class='amount'>{_fmt(item.amount, currency)}</td>"
            f"<td class='amount'>{item.percentage:.0f}%</td></tr>"
            for item in breakdown.items
        )
        or "<tr><td colspan='3' style='color:#888;text-align:center;padding:16px'>No expenses recorded</td></tr>"
    )

    if not budgets.items:
        budget_block = (
            "<div class='sub' style='margin-top:0'>No active budgets for this month.</div>"
        )
    else:
        rows = "".join(
            f"<tr><td>{escape(b.category_name)}</td>"
            f"<td class='amount'>{_fmt(b.budgeted, currency)}</td>"
            f"<td class='amount'>{_fmt(b.actual, currency)}</td>"
            f"<td class='amount {('negative' if b.utilization_pct > 100 else '')}'>"
            f"{b.utilization_pct:.0f}%</td></tr>"
            for b in budgets.items
        )
        budget_block = (
            "<table><thead><tr><th>Category</th><th>Budgeted</th><th>Actual</th>"
            "<th>Used</th></tr></thead><tbody>" + rows + "</tbody></table>"
        )

    html = _SUMMARY_HTML.format(
        month_label=escape(f"{calendar.month_name[m]} {year}"),
        income=_fmt(summary.income, currency),
        expense=_fmt(summary.expense, currency),
        net=_fmt(summary.net, currency),
        net_class="positive" if summary.net >= 0 else "negative",
        txn_count=summary.transaction_count,
        category_rows=cat_rows_html,
        budget_block=budget_block,
    )

    # Done with the database: give the connection back before waiting for
    # the render thread, which may be busy with other exports.
    await session.commit()
    # Rendering is CPU work (60 ms here, several times that on the server),
    # done on another thread so the event loop keeps answering requests.
    # They still slow down while it runs: the render competes for the same
    # CPU and the GIL. One at a time, since WeasyPrint's font handling isn't
    # safe in parallel threads, and a short queue, so a burst of exports
    # gets "try again" instead of waiting minutes.
    global _pdf_waiting
    if _pdf_waiting >= PDF_QUEUE_LIMIT:
        raise AppException(
            status_code=503,
            code="PDF_BUSY",
            message="A lot of PDFs are being made right now. Try again in a minute.",
        )
    _pdf_waiting += 1
    try:
        return await asyncio.get_running_loop().run_in_executor(_PDF_RENDERER, _render_pdf, html)
    finally:
        _pdf_waiting -= 1


_PDF_RENDERER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pdf")
# Exports rendering or waiting to render, and how many may.
_pdf_waiting = 0
PDF_QUEUE_LIMIT = 4
_warm_timer: asyncio.TimerHandle | None = None


def warm_pdf_renderer() -> None:
    """Load WeasyPrint and draw one small page on the render thread, so the
    first export after a restart costs what every later one does: unwarmed,
    the first export took 28 s at Render's free-plan CPU instead of about 3.
    Costs about 35 MB of memory, and while it runs (about 10 s on 0.1 CPU)
    other requests slow down, one by up to 3 s: once per boot, instead of
    on the first export's request.
    Started 30 s after boot, so it doesn't slow the server becoming ready
    (it did, by about 30 s on 0.1 CPU); a machine without WeasyPrint's
    native libraries just logs it."""

    def warm() -> None:
        try:
            _render_pdf(
                _SUMMARY_HTML.format(
                    month_label="",
                    income="₹0",
                    expense="₹0",
                    net="₹0",
                    net_class="positive",
                    txn_count=0,
                    category_rows="",
                    budget_block="",
                )
            )
        except Exception as exc:  # noqa: BLE001 - only a warm-up
            logger.warning("PDF renderer not warmed: %s", exc)

    global _warm_timer
    _warm_timer = asyncio.get_running_loop().call_later(WARM_AFTER_S, _PDF_RENDERER.submit, warm)


def stop_pdf_renderer() -> None:
    """At shutdown: drop the pending warm-up and any queued renders, so the
    process doesn't wait on them past Render's 30 s grace period. A render
    already running finishes (a thread can't be interrupted)."""
    if _warm_timer is not None:
        _warm_timer.cancel()
    _PDF_RENDERER.shutdown(wait=False, cancel_futures=True)


WARM_AFTER_S = 30.0


def _render_pdf(html: str) -> bytes:
    # Imported here, on the render thread: the first import costs seconds
    # of CPU on the server, and made on the event loop it stopped every
    # other request for that long. Lazy so that importing this module works
    # where WeasyPrint's native libraries are missing (it raises OSError,
    # which the endpoint turns into a 503).
    from weasyprint import HTML

    pdf: bytes = HTML(string=html).write_pdf()
    return pdf
