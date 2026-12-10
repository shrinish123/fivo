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
import { PageHeader } from "@/components/page-header";
import { DailySpendCard } from "@/components/daily-spend-card";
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
  const { user } = useUser();
  const range = currentMonthRange(user?.timezone || undefined);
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

  const exportCsv = async () => {
    setExportError(null);
    setExporting("csv");
    try {
      await downloadTransactionsCsv({
        date_from: range.start,
        date_to: range.end,
      });
    } catch (err) {
      setExportError(err instanceof ApiError ? err.message : "Download failed");
    } finally {
      setExporting(null);
    }
  };

  const exportPdf = async () => {
    setExportError(null);
    setExporting("pdf");
    try {
      await downloadMonthlySummaryPdf();
    } catch (err) {
      setExportError(err instanceof ApiError ? err.message : "Download failed");
    } finally {
      setExporting(null);
    }
  };

  const loadingValue = (
    <span className="inline-block h-6 w-32 animate-pulse rounded bg-surface-container-high" />
  );

  const stats: Array<{ label: string; value: React.ReactNode; meta: string }> = [
    {
      label: "Total liquidity",
      value: summary.loading ? (
        loadingValue
      ) : summary.error ? (
        <span className="text-[14px] font-normal text-error">{summary.error}</span>
      ) : (
        formatCurrency(Number(summary.data?.total_balance ?? 0), currency)
      ),
      meta: summary.data
        ? `Across ${summary.data.total_accounts} ${summary.data.total_accounts === 1 ? "account" : "accounts"}`
        : "—",
    },
    {
      label: "Monthly savings",
      value: monthSummary.loading ? (
        loadingValue
      ) : monthSummary.error ? (
        <span className="text-[14px] font-normal text-error">{monthSummary.error}</span>
      ) : (
        <span className={monthSavings < 0 ? "text-error" : undefined}>
          {monthSavings < 0
            ? `-${formatCurrency(Math.abs(monthSavings), currency)}`
            : formatCurrency(monthSavings, currency)}
        </span>
      ),
      meta: monthSummary.data
        ? `${monthSummary.data.transaction_count} transactions · ${formatCurrency(monthIncome, currency)} income`
        : "Income − Expenses, this month",
    },
    {
      label: "Net worth trend",
      value: summary.loading ? (
        loadingValue
      ) : summary.error ? (
        <span className="text-[14px] font-normal text-error">{summary.error}</span>
      ) : changePct == null ? (
        <span className="text-on-surface-variant">—</span>
      ) : (
        <span className={Number(changePct) >= 0 ? "text-primary" : "text-error"}>
          {Number(changePct) >= 0 ? "+" : ""}
          {Number(changePct).toFixed(1)}%
        </span>
      ),
      meta: summary.data
        ? `Aggregated across ${summary.data.total_accounts} ${summary.data.total_accounts === 1 ? "account" : "accounts"}`
        : "—",
    },
  ];

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Analytics"
        description="How your spending, savings and budgets are trending."
        actions={
          <>
            <button
              data-testid="export-csv"
              disabled={exporting !== null}
              onClick={() => void exportCsv()}
              className="ui-btn ui-btn-secondary"
            >
              <span className="material-symbols-outlined" aria-hidden>download</span>
              {exporting === "csv" ? "Exporting…" : "Export CSV"}
            </button>
            <button
              data-testid="export-pdf"
              disabled={exporting !== null}
              onClick={() => void exportPdf()}
              className="ui-btn ui-btn-secondary"
            >
              <span className="material-symbols-outlined" aria-hidden>picture_as_pdf</span>
              {exporting === "pdf" ? "Exporting…" : "Export PDF"}
            </button>
          </>
        }
      />

      {exportError && (
        <p data-testid="export-error" className="-mt-3 mb-6 text-[13px] text-error">
          {exportError}
        </p>
      )}

      {/* Stats strip: one panel, cells split by hairlines */}
      <section className="ui-panel mb-6 grid grid-cols-1 divide-y divide-outline-variant sm:grid-cols-3 sm:divide-x sm:divide-y-0">
        {stats.map((s) => (
          <div key={s.label} className="min-w-0 px-4 py-4">
            <p className="ui-label">{s.label}</p>
            <p className="ui-num mt-1.5 text-[22px] font-semibold tracking-[-0.02em] text-on-surface">
              {s.value}
            </p>
            <p className="ui-meta ui-num mt-1 truncate">{s.meta}</p>
          </div>
        ))}
      </section>

      <DailySpendCard />

      {/* Spending trend + category breakdown */}
      <div className="mb-6 grid grid-cols-1 gap-6 lg:grid-cols-5">
        <section className="ui-panel flex min-w-0 flex-col lg:col-span-3">
          <div className="ui-panel-header">
            <h2 className="ui-panel-title">Spending trend</h2>
            <span className="ui-meta">Last {trendPoints.length} months</span>
          </div>
          <div className="flex flex-1 flex-col px-4 py-4">
            {trend.loading ? (
              <p className="ui-meta">Loading…</p>
            ) : trend.error ? (
              <p className="text-[13px] text-error">{trend.error}</p>
            ) : trendPoints.length === 0 ? (
              <div className="py-10 text-center">
                <p className="text-[14px] font-medium">No data yet</p>
                <p className="ui-meta mt-1">
                  Monthly spend will chart here as you log expenses.
                </p>
              </div>
            ) : (
              <>
                <div className="flex h-[220px] items-end gap-2 border-b border-outline-variant">
                  {trendPoints.map((p, idx) => {
                    const h = (p.expense / maxTrendExpense) * 100;
                    const isCurrent = idx === trendPoints.length - 1;
                    return (
                      <div
                        key={p.month}
                        title={`${p.month}: ${formatCurrency(p.expense, currency)}`}
                        className={`flex-1 rounded-t-[3px] transition-colors ${
                          isCurrent ? "bg-primary" : "bg-primary/25 hover:bg-primary/40"
                        }`}
                        style={{ height: `${Math.max(2, h)}%` }}
                      />
                    );
                  })}
                </div>
                <div className="mt-2 flex gap-2">
                  {trendPoints.map((p) => {
                    const m = Number(p.month.split("-")[1]);
                    return (
                      <span key={p.month} className="ui-meta flex-1 text-center">
                        {MONTH_LABELS[m - 1] ?? p.month}
                      </span>
                    );
                  })}
                </div>
              </>
            )}
          </div>
        </section>

        <section className="ui-panel flex min-w-0 flex-col lg:col-span-2">
          <div className="ui-panel-header">
            <h2 className="ui-panel-title">Category breakdown</h2>
          </div>
          <div className="flex flex-1 flex-col items-center px-4 py-4">
            <div className="relative h-40 w-40">
              <svg className="h-full w-full -rotate-90" viewBox="0 0 36 36">
                <path
                  className="text-surface-container-high"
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
                    strokeWidth="3"
                  />
                ))}
              </svg>
              <div className="absolute inset-0 flex flex-col items-center justify-center">
                {categoryBreakdown.loading ? (
                  <span className="ui-meta">Loading…</span>
                ) : categoryBreakdown.error ? (
                  <span className="px-2 text-center text-[13px] text-error">
                    {categoryBreakdown.error}
                  </span>
                ) : (
                  <>
                    <span className="ui-num text-[20px] font-semibold tracking-[-0.02em]">
                      {formatCurrency(monthExpense, currency)}
                    </span>
                    <span className="ui-meta">Spent</span>
                  </>
                )}
              </div>
            </div>
            <div className="mt-4 w-full">
              {categoryBreakdown.loading ? (
                <p className="ui-meta text-center">Loading…</p>
              ) : categoryBreakdown.error ? (
                <p className="text-center text-[13px] text-error">
                  {categoryBreakdown.error}
                </p>
              ) : isMonthEmpty ? (
                <p className="ui-meta text-center">
                  Once you log a few transactions, your analytics will appear here.
                </p>
              ) : legend.length === 0 ? (
                <p className="ui-meta text-center">No expenses this month yet.</p>
              ) : (
                <ul className="space-y-1.5">
                  {legend.map((item, i) => {
                    const color = DONUT_COLORS[i] ?? DONUT_COLORS[DONUT_COLORS.length - 1];
                    return (
                      <li
                        key={item.category_name}
                        data-testid="category-legend-item"
                        className="ui-meta flex items-center gap-2"
                      >
                        <span className={`h-2 w-2 shrink-0 rounded-[2px] ${color.bar}`} />
                        <span className="min-w-0 flex-1 truncate">{item.category_name}</span>
                        <span className="ui-num text-on-surface">
                          {item.percentage.toFixed(0)}%
                        </span>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>
        </section>
      </div>

      <div className="mb-6">
        <InsightsPanel currency={currency} />
      </div>

      {/* Budget vs actual */}
      <section className="ui-panel">
        <div className="ui-panel-header">
          <h2 className="ui-panel-title">Budget vs actual</h2>
        </div>
        {budgets.loading ? (
          <p className="ui-meta px-4 py-4">Loading…</p>
        ) : budgets.error ? (
          <p className="px-4 py-4 text-[13px] text-error">{budgets.error}</p>
        ) : budgetItems.length === 0 ? (
          <div className="px-4 py-10 text-center">
            <p className="text-[14px] font-medium">No budgets</p>
            <p className="ui-meta mt-1">No active budgets for this month yet.</p>
          </div>
        ) : (
          <ul className="ui-list">
            {budgetItems.map((b) => (
              <BudgetRow
                key={b.budget_id}
                item={b}
                month={budgets.data?.month}
                currency={currency}
              />
            ))}
          </ul>
        )}
      </section>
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
    <li data-testid="budget-row">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        data-testid={`budget-row-toggle-${item.budget_id}`}
        className="block w-full px-4 py-3 text-left transition-colors hover:bg-surface-container-high"
      >
        <div className="mb-2 flex items-center justify-between gap-3">
          <span className="flex min-w-0 items-center gap-2 text-[14px] font-medium">
            <span
              className="material-symbols-outlined text-[18px] text-on-surface-variant"
              style={{
                transition: "transform 0.15s",
                transform: expanded ? "rotate(90deg)" : "rotate(0)",
              }}
              aria-hidden
            >
              chevron_right
            </span>
            <span className="truncate">{item.category_name}</span>
          </span>
          <span
            className={`ui-num shrink-0 text-[13px] ${
              over ? "text-error" : "text-on-surface-variant"
            }`}
          >
            {formatCurrency(item.actual, currency)} /{" "}
            {formatCurrency(item.budgeted, currency)} (
            {item.utilization_pct.toFixed(0)}%)
          </span>
        </div>
        <div className="ml-[26px] h-1.5 overflow-hidden rounded-full bg-surface-container-high">
          <div
            className={`h-full ${over ? "bg-error" : "bg-primary"}`}
            style={{ width: `${pct}%` }}
          />
        </div>
      </button>

      {expanded && (
        <div
          data-testid={`budget-row-contributions-${item.budget_id}`}
          className="ml-[42px] mr-4 mb-3 border-l border-outline-variant pl-3"
        >
          {contributions.loading ? (
            <p className="ui-meta py-2">Loading…</p>
          ) : contributions.error ? (
            <p className="py-2 text-[13px] text-error">{contributions.error}</p>
          ) : items.length === 0 ? (
            <p className="ui-meta py-2">
              No contributions this month — the bar is at zero.
            </p>
          ) : (
            <>
              <p className="ui-label pt-1 pb-1">
                {items.length} contribution{items.length === 1 ? "" : "s"}
              </p>
              <div>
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
    </li>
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
    <div data-testid="budget-contribution" className="flex items-center gap-3 py-1.5">
      <span className="material-symbols-outlined text-[16px] text-on-surface-variant" aria-hidden>
        {pickIcon(undefined, "expense")}
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate text-[14px] font-medium text-on-surface">
          {c.merchant_name}
        </p>
        <p className="ui-meta mt-0.5 flex flex-wrap items-center gap-1.5">
          <Tooltip
            label={formatExact(c.occurred_at, timezone)}
            className="cursor-pointer"
          >
            {dateLabel}
          </Tooltip>
          {c.is_distributed && (
            <>
              <span>·</span>
              <span className="ui-chip ui-num">
                <span className="material-symbols-outlined" aria-hidden>splitscreen</span>
                {formatCurrency(c.contribution, currency)} of{" "}
                {formatCurrency(c.source_amount, currency)} · {c.distribution_months}
                {c.distribution_months === 1 ? " mo" : " mo"}
              </span>
            </>
          )}
        </p>
      </div>
      <span className="ui-num shrink-0 text-[14px] font-medium text-on-surface">
        {formatCurrency(c.contribution, currency)}
      </span>
    </div>
  );
}
