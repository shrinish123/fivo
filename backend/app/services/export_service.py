import calendar
import csv
import io
import logging
import uuid
from datetime import date
from html import escape

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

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
    stmt = (
        select(Transaction, Category.name)
        .outerjoin(Category, Transaction.category_id == Category.id)
        .where(Transaction.user_id == user_id)
        .order_by(Transaction.occurred_at.desc())
    )
    if date_from:
        stmt = stmt.where(Transaction.occurred_at >= date_from)
    if date_to:
        # Inclusive end-of-day
        from datetime import datetime, time

        stmt = stmt.where(Transaction.occurred_at <= datetime.combine(date_to, time.max))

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
        t: Transaction = row.Transaction
        cat_name: str | None = row.name
        writer.writerow(
            [
                t.occurred_at.isoformat(),
                t.merchant_name,
                f"{float(t.amount):.2f}",
                t.transaction_type,
                cat_name or "",
                t.payment_method,
                t.status,
                (t.description or "").replace("\n", " "),
            ]
        )
    return out.getvalue()


_SUMMARY_HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Fivo monthly summary</title>
<style>
  @page {{ size: A4; margin: 18mm; }}
  body {{ font-family: -apple-system, "Helvetica Neue", Helvetica, Arial, "DejaVu Sans", sans-serif; color: #1a1a1a; }}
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
    # Lazy import so importing this module doesn't blow up where the native
    # libs are missing (e.g. when only the CSV path is exercised).
    from weasyprint import HTML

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

    pdf: bytes = HTML(string=html).write_pdf()
    return pdf
