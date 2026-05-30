"use client";

import {
  getAccountsSummary,
  getRecentTransactions,
  listTransactions,
} from "@fivo/api";

import { BudgetProgressCard } from "@/components/budget-progress-card";
import { InsightsFeedCard } from "@/components/insights-feed-card";
import { OnboardingModal } from "@/components/onboarding-modal";
import { Tooltip } from "@/components/tooltip";
import { useUser } from "@/components/user-provider";
import { useVoice } from "@/components/voice-provider";
import { useApi } from "@/hooks/use-api";
import {
  currentMonthRange,
  describeDistribution,
  formatCurrency,
  formatExact,
  pickIcon,
  relativeTime,
} from "@/lib/format";

export default function DashboardHome() {
  const { refreshTick } = useVoice();
  const { user } = useUser();
  const timezone = user?.timezone || undefined;
  const summary = useApi(() => getAccountsSummary(), [refreshTick]);
  const recent = useApi(() => getRecentTransactions(4), [refreshTick]);

  const range = currentMonthRange();
  const month = useApi(
    () =>
      listTransactions({
        per_page: 100,
        date_from: range.start,
        date_to: range.end,
      }),
    [range.start, range.end, refreshTick],
  );

  const currency = summary.data?.currency ?? "USD";

  let monthIncome = 0;
  let monthExpense = 0;
  if (month.data) {
    for (const group of month.data.groups) {
      for (const t of group.transactions) {
        if (t.transaction_type === "income") monthIncome += t.amount;
        else if (t.transaction_type === "expense") monthExpense += t.amount;
      }
    }
  }

  return (
    <div className="max-w-6xl mx-auto space-y-10">
      <OnboardingModal />

      <div className="grid grid-cols-12 gap-8">
        {/* Financial Snapshot takes the left 8 columns; AI Insight fills the
            right 4 columns alongside it. */}
        <section className="col-span-12 lg:col-span-8 bg-surface rounded-xl p-8 border border-outline-variant/30 shadow-sm">
          <div className="flex justify-between items-start mb-10">
            <div>
              <p className="text-xs text-on-surface-variant mb-2 tracking-widest uppercase font-label">
                Total Balance
              </p>
              <h2 className="text-5xl font-headline font-bold text-on-surface">
                {summary.loading ? (
                  <span className="inline-block h-12 w-64 bg-surface-container-high rounded animate-pulse" />
                ) : summary.error ? (
                  <span className="text-error text-2xl">{summary.error}</span>
                ) : (
                  formatCurrency(summary.data?.total_balance ?? 0, currency)
                )}
              </h2>
              {summary.data && (
                <p className="text-xs text-on-surface-variant mt-2 font-label">
                  Across {summary.data.total_accounts}{" "}
                  {summary.data.total_accounts === 1 ? "account" : "accounts"}
                </p>
              )}
            </div>
            {summary.data?.change_percentage != null && (
              <div className="flex items-center space-x-2 bg-surface-container-low px-4 py-2 rounded-lg border border-outline-variant/40">
                <span className="material-symbols-outlined text-primary text-sm">
                  {summary.data.change_percentage >= 0
                    ? "trending_up"
                    : "trending_down"}
                </span>
                <span className="text-sm font-medium text-primary">
                  {summary.data.change_percentage >= 0 ? "+" : ""}
                  {summary.data.change_percentage.toFixed(1)}%{" "}
                  <span className="text-on-surface-variant/60 font-normal ml-1">
                    vs last month
                  </span>
                </span>
              </div>
            )}
          </div>

          {/* Income / Expenses (this month, computed client-side) */}
          <div className="grid grid-cols-2 gap-6">
            <div className="bg-surface-container-low p-5 rounded-xl border border-outline-variant/30">
              <div className="flex items-center space-x-3 mb-2">
                <div className="w-8 h-8 rounded-full bg-primary/10 flex items-center justify-center">
                  <span className="material-symbols-outlined text-primary text-lg">
                    arrow_downward
                  </span>
                </div>
                <span className="text-xs text-on-surface-variant uppercase tracking-widest font-label">
                  Income (this month)
                </span>
              </div>
              <p className="text-2xl font-headline font-semibold text-on-surface">
                {month.loading
                  ? "…"
                  : formatCurrency(monthIncome, currency)}
              </p>
            </div>
            <div className="bg-surface-container-low p-5 rounded-xl border border-outline-variant/30">
              <div className="flex items-center space-x-3 mb-2">
                <div className="w-8 h-8 rounded-full bg-error/10 flex items-center justify-center">
                  <span className="material-symbols-outlined text-error text-lg">
                    arrow_upward
                  </span>
                </div>
                <span className="text-xs text-on-surface-variant uppercase tracking-widest font-label">
                  Expenses (this month)
                </span>
              </div>
              <p className="text-2xl font-headline font-semibold text-on-surface">
                {month.loading
                  ? "…"
                  : formatCurrency(monthExpense, currency)}
              </p>
            </div>
          </div>
        </section>

        {/* AI insight rail — sits next to Financial Snapshot on desktop,
            stacks below on mobile. Shows the single most-relevant insight;
            the full multi-card panel lives on /analytics. */}
        <div className="col-span-12 lg:col-span-4">
          <InsightsFeedCard refreshKey={refreshTick} limit={1} />
        </div>
      </div>

      <BudgetProgressCard refreshKey={refreshTick} />

      {/* Recent Activity */}
      <section>
        <div className="flex justify-between items-center mb-8">
          <h2 className="text-2xl font-headline font-bold text-on-surface">
            Recent Activity
          </h2>
        </div>
        <div className="bg-surface rounded-xl overflow-hidden border border-outline-variant/30">
          {recent.loading ? (
            <div className="p-10 text-center text-on-surface-variant text-sm">
              Loading…
            </div>
          ) : recent.error ? (
            <div className="p-10 text-center text-error text-sm">
              {recent.error}
            </div>
          ) : !recent.data || recent.data.length === 0 ? (
            <div className="p-12 text-center">
              <span className="material-symbols-outlined text-outline text-4xl mb-3 block">
                receipt_long
              </span>
              <p className="text-on-surface font-medium mb-1">No transactions yet</p>
              <p className="text-on-surface-variant text-sm">
                Your activity will show up here once you log your first transaction.
              </p>
            </div>
          ) : (
            recent.data.map((tx) => {
              const isExpense = tx.transaction_type === "expense";
              const sign = isExpense ? "-" : "+";
              const amount = `${sign}${formatCurrency(tx.amount, currency)}`;
              return (
                <div
                  key={tx.id}
                  className="flex items-center justify-between p-5 hover:bg-surface-container-low transition-colors cursor-pointer group"
                >
                  <div className="flex items-center space-x-5">
                    <div className="w-12 h-12 rounded-xl bg-surface-container-highest flex items-center justify-center group-hover:bg-surface-container transition-colors">
                      <span className="material-symbols-outlined text-on-surface-variant">
                        {pickIcon(tx.category?.name, tx.transaction_type)}
                      </span>
                    </div>
                    <div>
                      <p className="font-headline font-semibold text-on-surface">
                        {tx.merchant_name}
                      </p>
                      <p className="text-xs text-on-surface-variant uppercase tracking-widest font-medium flex items-center gap-3">
                        <Tooltip
                          label={formatExact(tx.occurred_at, timezone)}
                          className="cursor-pointer"
                        >
                          {(tx.category?.name ?? tx.transaction_type)} &bull;{" "}
                          {relativeTime(tx.occurred_at)}
                        </Tooltip>
                        {tx.recurring_transaction_id && (
                          <span
                            data-testid="recent-recurring-badge"
                            title="Created by a recurring rule"
                            className="inline-flex items-center gap-1 text-primary normal-case tracking-wide cursor-pointer"
                          >
                            <span
                              className="material-symbols-outlined text-[13px]"
                              style={{ fontVariationSettings: "'FILL' 1" }}
                            >
                              event_repeat
                            </span>
                            Recurring
                          </span>
                        )}
                        {tx.distribution && (
                          <Tooltip
                            label={describeDistribution(
                              tx.distribution,
                              currency,
                            )}
                            className="cursor-pointer"
                          >
                            <span
                              data-testid="recent-distributed-badge"
                              className="inline-flex items-center gap-1 text-primary normal-case tracking-wide"
                            >
                              <span
                                className="material-symbols-outlined text-[13px]"
                                style={{ fontVariationSettings: "'FILL' 1" }}
                              >
                                splitscreen
                              </span>
                              Distributed
                            </span>
                          </Tooltip>
                        )}
                      </p>
                    </div>
                  </div>
                  <p
                    className={`text-lg font-headline font-bold ${isExpense ? "text-error" : "text-primary"}`}
                  >
                    {amount}
                  </p>
                </div>
              );
            })
          )}
        </div>
      </section>
    </div>
  );
}
