"use client";

import {
  ApiError,
  downloadMonthlySummaryPdf,
  downloadTransactionsCsv,
  getAccountsSummary,
  getBudgetContributions,
  getBudgetVsActual,
  getCategoryBreakdown,
  getMonthlySummary,
  getSpendingTrend,
  type BudgetContributionsResponse,
  type BudgetVsActualItem,
} from "@fivo/api";
import { useState } from "react";

import { InsightsPanel } from "@/components/insights-panel";
import { Tooltip } from "@/components/tooltip";
import { useUser } from "@/components/user-provider";
import { useApi } from "@/hooks/use-api";
import {
  currentMonthRange,
  formatCurrency,
  formatExact,
  pickIcon,
} from "@/lib/format";

const DONUT_COLORS = [
  { bar: "bg-primary", text: "text-primary" },
  { bar: "bg-tertiary", text: "text-tertiary" },
  { bar: "bg-secondary", text: "text-secondary" },
  { bar: "bg-surface-container-highest", text: "text-on-surface-variant" },
  { bar: "bg-outline-variant/40", text: "text-outline-variant" },
];

const MONTH_LABELS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

export default function AnalyticsPage() {
  const [exportError, setExportError] = useState<string | null>(null);
  const [exporting, setExporting] = useState<"csv" | "pdf" | null>(null);
  const summary = useApi(() => getAccountsSummary());
  const range = currentMonthRange();
  const monthSummary = useApi(() => getMonthlySummary());
  const categoryBreakdown = useApi(
    () =>
      getCategoryBreakdown({
        date_from: range.start,
        date_to: range.end,
        transaction_type: "expense",
        limit: 4,
      }),
    [range.start, range.end],
  );
  const trend = useApi(() => getSpendingTrend(6));
  const budgets = useApi(() => getBudgetVsActual());

  const currency = summary.data?.currency ?? "USD";
  const monthIncome = monthSummary.data?.income ?? 0;
  const monthExpense = monthSummary.data?.expense ?? 0;
  const monthSavings = monthSummary.data?.net ?? 0;
  const isMonthEmpty =
    !!monthSummary.data && monthSummary.data.transaction_count === 0;
  const legend = categoryBreakdown.data?.items ?? [];
  const changePct = summary.data?.change_percentage;
  const trendPoints = trend.data?.months ?? [];
  const maxTrendExpense = Math.max(1, ...trendPoints.map((p) => p.expense));
  const budgetItems = budgets.data?.items ?? [];

  // Donut: compute strokeDasharray + offset for each segment (out of 100).
  const donutSegments = legend.slice(0, 4).map((item) => item.percentage);
  let runningOffset = 0;
  const donutSlices = donutSegments.map((pct) => {
    const slice = { length: pct, offset: -runningOffset };
    runningOffset += pct;
    return slice;
  });

  return (
    <div className="max-w-6xl mx-auto space-y-10">
      <section className="flex items-end justify-between gap-6 flex-wrap">
        <div>
          <h2 className="text-[3.5rem] font-extrabold tracking-tight font-headline leading-none mb-2">
            Financial Analytics
          </h2>
          <p className="text-on-surface-variant text-lg">
            Detailed visualization of your liquidity and spending patterns.
          </p>
        </div>
        <div className="flex flex-col items-end gap-2">
          <div className="flex gap-2">
            <button
              data-testid="export-csv"
              disabled={exporting !== null}
              onClick={async () => {
                setExportError(null);
                setExporting("csv");
                try {
                  await downloadTransactionsCsv({
                    date_from: range.start,
                    date_to: range.end,
                  });
                } catch (err) {
                  setExportError(
                    err instanceof ApiError ? err.message : "Download failed",
                  );
                } finally {
                  setExporting(null);
                }
              }}
              className="px-4 py-2 rounded-lg bg-surface-container text-on-surface text-xs font-bold uppercase tracking-widest border border-outline-variant/50 hover:bg-surface-container-high disabled:opacity-40 transition"
            >
              {exporting === "csv" ? "Exporting…" : "Export CSV"}
            </button>
            <button
              data-testid="export-pdf"
              disabled={exporting !== null}
              onClick={async () => {
                setExportError(null);
                setExporting("pdf");
                try {
                  await downloadMonthlySummaryPdf();
                } catch (err) {
                  setExportError(
                    err instanceof ApiError ? err.message : "Download failed",
                  );
                } finally {
                  setExporting(null);
                }
              }}
              className="px-4 py-2 rounded-lg bg-primary text-on-primary text-xs font-bold uppercase tracking-widest hover:opacity-90 disabled:opacity-40 transition"
            >
              {exporting === "pdf" ? "Exporting…" : "Export PDF"}
            </button>
          </div>
          {exportError && (
            <p data-testid="export-error" className="text-xs text-error">
              {exportError}
            </p>
          )}
        </div>
      </section>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        <div className="bg-surface-container rounded-[1.5rem] p-8 relative overflow-hidden group">
          <div className="absolute top-0 right-0 w-32 h-32 bg-primary/5 rounded-full -mr-16 -mt-16 blur-3xl" />
          <p className="text-xs font-bold uppercase tracking-widest text-on-surface-variant mb-4">
            Total Liquidity
          </p>
          <div className="flex items-baseline gap-1 min-h-[2.5rem]">
            {summary.loading ? (
              <span className="text-on-surface-variant text-sm">Loading…</span>
            ) : summary.error ? (
              <span className="text-error text-sm">{summary.error}</span>
            ) : (
              <span className="text-4xl font-bold font-headline">
                {formatCurrency(Number(summary.data?.total_balance ?? 0), currency)}
              </span>
            )}
          </div>
          <div className="mt-6 flex items-center gap-2 text-on-surface-variant">
            <span className="material-symbols-outlined text-sm">
              account_balance
            </span>
            <span className="text-xs font-semibold">
              {summary.data
                ? `Across ${summary.data.total_accounts} ${summary.data.total_accounts === 1 ? "account" : "accounts"}`
                : "—"}
            </span>
          </div>
        </div>

        <div className="bg-surface-container rounded-[1.5rem] p-8 relative overflow-hidden">
          <p className="text-xs font-bold uppercase tracking-widest text-on-surface-variant mb-4">
            Monthly Savings
          </p>
          <div className="flex items-baseline gap-1 min-h-[2.5rem]">
            {monthSummary.loading ? (
              <span className="text-on-surface-variant text-sm">Loading…</span>
            ) : monthSummary.error ? (
              <span className="text-error text-sm">{monthSummary.error}</span>
            ) : (
              <span
                className={`text-4xl font-bold font-headline ${monthSavings < 0 ? "text-error" : ""}`}
              >
                {monthSavings < 0
                  ? `-${formatCurrency(Math.abs(monthSavings), currency)}`
                  : formatCurrency(monthSavings, currency)}
              </span>
            )}
          </div>
          <div className="mt-6 flex items-center gap-2 text-on-surface-variant">
            <span className="material-symbols-outlined text-sm">savings</span>
            <span className="text-xs font-semibold">
              {monthSummary.data
                ? `${monthSummary.data.transaction_count} transactions · ${formatCurrency(monthIncome, currency)} income`
                : "Income − Expenses, this month"}
            </span>
          </div>
        </div>

        <div className="bg-surface-container rounded-[1.5rem] p-8 relative overflow-hidden bg-gradient-to-br from-surface-container to-surface-container-high">
          <p className="text-xs font-bold uppercase tracking-widest text-on-surface-variant mb-4">
            Net Worth Trend
          </p>
          <div className="flex items-baseline gap-1 min-h-[2.5rem]">
            {summary.loading ? (
              <span className="text-on-surface-variant text-sm">Loading…</span>
            ) : summary.error ? (
              <span className="text-error text-sm">{summary.error}</span>
            ) : changePct == null ? (
              <span className="text-4xl font-bold font-headline text-on-surface-variant">
                —
              </span>
            ) : (
              <>
                <span
                  className={`text-4xl font-bold font-headline ${Number(changePct) >= 0 ? "text-primary" : "text-error"}`}
                >
                  {Number(changePct) >= 0 ? "+" : ""}
                  {Number(changePct).toFixed(1)}
                </span>
                <span
                  className={`text-2xl font-medium ${Number(changePct) >= 0 ? "text-primary-container" : "text-error"}`}
                >
                  %
                </span>
              </>
            )}
          </div>
          <div className="mt-6 flex items-center gap-2 text-on-surface-variant">
            <span className="material-symbols-outlined text-sm">insights</span>
            <span className="text-xs font-semibold">
              {summary.data
                ? `Aggregated across ${summary.data.total_accounts} ${summary.data.total_accounts === 1 ? "account" : "accounts"}`
                : "—"}
            </span>
          </div>
        </div>
      </div>

      {/* Spending Trend + Donut */}
      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        <div className="lg:col-span-3 bg-surface-container rounded-[1.5rem] p-8 flex flex-col">
          <div className="flex justify-between items-center mb-10">
            <h3 className="text-xl font-bold font-headline">Spending Trend</h3>
            <span className="px-3 py-1 rounded-lg bg-surface-container-high text-xs font-semibold text-primary">
              {trendPoints.length} Months
            </span>
          </div>
          {trend.loading ? (
            <p className="text-sm text-on-surface-variant">Loading…</p>
          ) : trend.error ? (
            <p className="text-sm text-error">{trend.error}</p>
          ) : trendPoints.length === 0 ? (
            <p className="text-sm text-on-surface-variant">No data yet.</p>
          ) : (
            <>
              <div className="flex-1 w-full relative min-h-[300px] flex items-end gap-2">
                {trendPoints.map((p) => {
                  const h = (p.expense / maxTrendExpense) * 100;
                  return (
                    <div
                      key={p.month}
                      title={`${p.month}: ${formatCurrency(p.expense, currency)}`}
                      className="flex-1 bg-gradient-to-t from-primary/30 to-primary/5 rounded-t-lg relative group"
                      style={{ height: `${Math.max(2, h)}%` }}
                    >
                      <div className="absolute top-0 left-1/2 -translate-x-1/2 -mt-1 w-2 h-2 rounded-full bg-primary shadow-[0_0_10px_rgba(107,216,203,1)]" />
                    </div>
                  );
                })}
              </div>
              <div className="flex justify-between mt-4 text-[10px] uppercase tracking-widest text-on-surface-variant font-bold px-2">
                {trendPoints.map((p) => {
                  const m = Number(p.month.split("-")[1]);
                  return (
                    <span key={p.month}>{MONTH_LABELS[m - 1] ?? p.month}</span>
                  );
                })}
              </div>
            </>
          )}
        </div>

        <div className="lg:col-span-2 bg-surface-container rounded-[1.5rem] p-8 flex flex-col items-center justify-center">
          <h3 className="text-xl font-bold font-headline self-start mb-8">
            Category Breakdown
          </h3>
          <div className="relative w-48 h-48 mb-8">
            <svg className="w-full h-full -rotate-90" viewBox="0 0 36 36">
              <path
                className="text-primary/10"
                d="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831"
                fill="none"
                stroke="currentColor"
                strokeWidth="3"
              />
              {donutSlices.map((slice, i) => (
                <path
                  key={i}
                  className={DONUT_COLORS[i]?.text ?? "text-outline-variant"}
                  d="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831"
                  fill="none"
                  stroke="currentColor"
                  strokeDasharray={`${slice.length}, 100`}
                  strokeDashoffset={slice.offset}
                  strokeLinecap="round"
                  strokeWidth="3.5"
                />
              ))}
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center">
              {categoryBreakdown.loading ? (
                <span className="text-sm text-on-surface-variant">Loading…</span>
              ) : categoryBreakdown.error ? (
                <span className="text-sm text-error px-2 text-center">
                  {categoryBreakdown.error}
                </span>
              ) : (
                <>
                  <span className="text-2xl font-bold font-headline">
                    {formatCurrency(monthExpense, currency)}
                  </span>
                  <span className="text-[10px] uppercase font-bold text-on-surface-variant">
                    Spent
                  </span>
                </>
              )}
            </div>
          </div>
          <div className="w-full">
            {categoryBreakdown.loading ? (
              <p className="text-xs text-on-surface-variant text-center">
                Loading…
              </p>
            ) : categoryBreakdown.error ? (
              <p className="text-xs text-error text-center">
                {categoryBreakdown.error}
              </p>
            ) : isMonthEmpty ? (
              <p className="text-xs text-on-surface-variant text-center leading-relaxed">
                Once you log a few transactions, your analytics will appear here.
              </p>
            ) : legend.length === 0 ? (
              <p className="text-xs text-on-surface-variant text-center">
                No expenses this month yet.
              </p>
            ) : (
              <div className="grid grid-cols-2 gap-4">
                {legend.map((item, i) => {
                  const color = DONUT_COLORS[i] ?? DONUT_COLORS[DONUT_COLORS.length - 1];
                  return (
                    <div
                      key={item.category_name}
                      className="flex items-center gap-2"
                    >
                      <div
                        className={`w-2 h-2 rounded-full shrink-0 ${color.bar}`}
                      />
                      <span className="text-xs font-medium text-on-surface-variant truncate">
                        {item.category_name} ({item.percentage.toFixed(0)}%)
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </div>

      <InsightsPanel currency={currency} />

      {/* Budget vs Actual */}
      <div className="bg-surface-container rounded-[1.5rem] p-8">
        <h3 className="text-xl font-bold font-headline mb-6">Budget vs Actual</h3>
        {budgets.loading ? (
          <p className="text-sm text-on-surface-variant">Loading…</p>
        ) : budgets.error ? (
          <p className="text-sm text-error">{budgets.error}</p>
        ) : budgetItems.length === 0 ? (
          <p className="text-sm text-on-surface-variant">
            No active budgets for this month yet.
          </p>
        ) : (
          <div className="space-y-3">
            {budgetItems.map((b) => (
              <BudgetRow
                key={b.budget_id}
                item={b}
                month={budgets.data?.month}
                currency={currency}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function BudgetRow({
  item,
  month,
  currency,
}: {
  item: BudgetVsActualItem;
  month: string | undefined;
  currency: string;
}) {
  const [expanded, setExpanded] = useState(false);
  const { user } = useUser();
  const timezone = user?.timezone || undefined;
  // Fetch contributions only after the row is expanded — avoids N+1 requests
  // when most rows stay collapsed.
  const contributions = useApi<BudgetContributionsResponse | null>(
    () =>
      expanded
        ? getBudgetContributions({
            month,
            categoryId: item.category_id ?? null,
          })
        : Promise.resolve(null),
    [expanded, month, item.category_id],
  );

  const pct = Math.min(100, item.utilization_pct);
  const over = item.utilization_pct > 100;
  const items = contributions.data?.items ?? [];

  return (
    <div data-testid="budget-row" className="rounded-2xl">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        data-testid={`budget-row-toggle-${item.budget_id}`}
        className="w-full text-left rounded-xl px-3 py-2.5 hover:bg-surface-container-low transition-colors"
      >
        <div className="flex justify-between items-end mb-2">
          <span className="text-sm font-semibold flex items-center gap-2">
            <span
              className="material-symbols-outlined text-[18px] text-on-surface-variant"
              style={{
                transition: "transform 0.15s",
                transform: expanded ? "rotate(90deg)" : "rotate(0)",
              }}
            >
              chevron_right
            </span>
            {item.category_name}
          </span>
          <span
            className={`text-xs font-bold tabular-nums ${
              over ? "text-error" : "text-on-surface-variant"
            }`}
          >
            {formatCurrency(item.actual, currency)} /{" "}
            {formatCurrency(item.budgeted, currency)} (
            {item.utilization_pct.toFixed(0)}%)
          </span>
        </div>
        <div className="w-full h-2 rounded-full bg-surface-container-high overflow-hidden">
          <div
            className={`h-full ${over ? "bg-error" : "bg-primary"}`}
            style={{ width: `${pct}%` }}
          />
        </div>
      </button>

      {expanded && (
        <div
          data-testid={`budget-row-contributions-${item.budget_id}`}
          className="mt-2 ml-6 mr-1 pl-4 border-l-2 border-outline-variant/40"
        >
          {contributions.loading ? (
            <p className="text-xs text-on-surface-variant py-3">Loading…</p>
          ) : contributions.error ? (
            <p className="text-xs text-error py-3">{contributions.error}</p>
          ) : items.length === 0 ? (
            <p className="text-xs text-on-surface-variant py-3 italic">
              No contributions this month — the bar is at zero.
            </p>
          ) : (
            <>
              <p className="text-[10px] uppercase tracking-widest font-bold text-on-surface-variant pt-2 pb-1">
                {items.length} contribution{items.length === 1 ? "" : "s"}
              </p>
              <div className="space-y-1">
                {items.map((c) => (
                  <ContributionRow
                    key={`${c.transaction_id}-${c.is_distributed ? "d" : "n"}`}
                    c={c}
                    currency={currency}
                    timezone={timezone}
                  />
                ))}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}

function ContributionRow({
  c,
  currency,
  timezone,
}: {
  c: BudgetContributionsResponse["items"][number];
  currency: string;
  timezone?: string;
}) {
  const dateLabel = new Date(c.occurred_at).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    timeZone: timezone || undefined,
  });
  return (
    <div
      data-testid="budget-contribution"
      className="flex items-center gap-3 px-2 py-2 rounded-lg hover:bg-surface-container-low transition-colors"
    >
      <div className="w-8 h-8 rounded-lg bg-surface-container-highest flex items-center justify-center shrink-0">
        <span className="material-symbols-outlined text-[16px] text-on-surface-variant">
          {pickIcon(undefined, "expense")}
        </span>
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-sm text-on-surface truncate font-medium">
          {c.merchant_name}
        </p>
        <p className="text-[11px] text-on-surface-variant flex items-center gap-1.5 flex-wrap mt-0.5">
          <Tooltip
            label={formatExact(c.occurred_at, timezone)}
            className="cursor-pointer"
          >
            {dateLabel}
          </Tooltip>
          {c.is_distributed && (
            <>
              <span className="text-outline-variant">·</span>
              <span className="inline-flex items-center gap-1 text-primary font-semibold">
                <span
                  className="material-symbols-outlined text-[12px]"
                  style={{ fontVariationSettings: "'FILL' 1" }}
                >
                  splitscreen
                </span>
                {formatCurrency(c.contribution, currency)} of{" "}
                {formatCurrency(c.source_amount, currency)} · {c.distribution_months}
                {c.distribution_months === 1 ? " mo" : " mo"}
              </span>
            </>
          )}
        </p>
      </div>
      <span className="text-sm tabular-nums font-bold text-on-surface shrink-0">
        {formatCurrency(c.contribution, currency)}
      </span>
    </div>
  );
}
