"use client";

import {
  getAccountsSummary,
  getRecentTransactions,
  listTransactions,
} from "@fivo/api";
import Link from "next/link";

import { BudgetProgressCard } from "@/components/budget-progress-card";
import { CallBadge } from "@/components/call-badge";
import { DemoGuide } from "@/components/demo-guide";
import { NextDuesCard } from "@/components/next-dues-card";
import { StreakCard } from "@/components/streak-card";
import { WeeklyGoalCard } from "@/components/weekly-goal-card";
import { InsightsFeedCard } from "@/components/insights-feed-card";
import { OnboardingModal } from "@/components/onboarding-modal";
import { PageHeader } from "@/components/page-header";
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
  const { refreshTick, openVoice } = useVoice();
  const { user } = useUser();
  const timezone = user?.timezone || undefined;
  const summary = useApi(() => getAccountsSummary(), [refreshTick]);
  const recent = useApi(() => getRecentTransactions(8), [refreshTick]);

  const range = currentMonthRange(timezone);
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

  const greeting = (() => {
    const h = new Date().getHours();
    return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  })();

  const stats: Array<{ label: string; value: React.ReactNode; meta?: string }> = [
    {
      label: "Total balance",
      value: summary.loading ? (
        <span className="inline-block h-6 w-32 animate-pulse rounded bg-surface-container-high" />
      ) : summary.error ? (
        <span className="text-[14px] text-error">{summary.error}</span>
      ) : (
        formatCurrency(summary.data?.total_balance ?? 0, currency)
      ),
      meta: summary.data
        ? `Across ${summary.data.total_accounts} ${summary.data.total_accounts === 1 ? "account" : "accounts"}`
        : undefined,
    },
    {
      label: "Income this month",
      value: month.loading ? "…" : formatCurrency(monthIncome, currency),
    },
    {
      label: "Spent this month",
      value: month.loading ? "…" : formatCurrency(monthExpense, currency),
      meta:
        summary.data?.change_percentage != null
          ? `${summary.data.change_percentage >= 0 ? "+" : ""}${summary.data.change_percentage.toFixed(1)}% vs last month`
          : undefined,
    },
  ];

  return (
    <div className="mx-auto max-w-6xl">
      <OnboardingModal />

      <PageHeader
        title={`${greeting}${user?.first_name ? `, ${user.first_name}` : ""}`}
        description="Where your money stands this month."
        actions={
          <>
            <Link href="/app/transactions" className="ui-btn ui-btn-secondary">
              View transactions
            </Link>
            <button onClick={() => openVoice()} className="ui-btn ui-btn-primary">
              <span className="material-symbols-outlined" aria-hidden>mic</span>
              Log an expense
            </button>
          </>
        }
      />

      <DemoGuide />

      {/* Stats strip: one panel, cells split by hairlines */}
      <section className="ui-panel mb-6 grid grid-cols-1 divide-y divide-outline-variant sm:grid-cols-3 sm:divide-x sm:divide-y-0">
        {stats.map((s) => (
          <div key={s.label} className="px-4 py-4">
            <p className="ui-label">{s.label}</p>
            <p className="ui-num mt-1.5 text-[22px] font-semibold tracking-[-0.02em] text-on-surface">
              {s.value}
            </p>
            {s.meta && <p className="ui-meta ui-num mt-1">{s.meta}</p>}
          </div>
        ))}
      </section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        {/* Recent activity */}
        <section className="ui-panel min-w-0">
          <div className="ui-panel-header">
            <h2 className="ui-panel-title">Recent activity</h2>
            <Link href="/app/transactions" className="ui-btn ui-btn-ghost ui-btn-sm">
              View all
            </Link>
          </div>
          {recent.loading ? (
            <p className="ui-meta px-4 py-6">Loading…</p>
          ) : recent.error ? (
            <p className="px-4 py-6 text-[13px] text-error">{recent.error}</p>
          ) : !recent.data || recent.data.length === 0 ? (
            <div className="px-4 py-10 text-center">
              <p className="text-[14px] font-medium">No transactions yet</p>
              <p className="ui-meta mt-1">
                Your activity will show up here once you log your first transaction.
              </p>
            </div>
          ) : (
            <ul className="ui-list">
              {recent.data.map((tx) => {
                const isExpense = tx.transaction_type === "expense";
                const amount = `${isExpense ? "−" : "+"}${formatCurrency(tx.amount, currency)}`;
                return (
                  <li key={tx.id} className="ui-row ui-row-hover">
                    <span className="material-symbols-outlined text-[18px] text-on-surface-variant" aria-hidden>
                      {pickIcon(tx.category?.name, tx.transaction_type)}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[14px] font-medium text-on-surface">
                        {tx.merchant_name}
                      </p>
                      <div className="ui-meta mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1">
                        <Tooltip
                          label={formatExact(tx.occurred_at, timezone)}
                          className="cursor-pointer"
                        >
                          {tx.category?.name ?? "Uncategorized"} ·{" "}
                          {relativeTime(tx.occurred_at)}
                        </Tooltip>
                        {tx.recurring_transaction_id && (
                          <span
                            data-testid="recent-recurring-badge"
                            title="Created by a recurring rule"
                            className="ui-chip"
                          >
                            <span className="material-symbols-outlined" aria-hidden>event_repeat</span>
                            Recurring
                          </span>
                        )}
                        {tx.voice_call_id && (
                          <CallBadge callId={tx.voice_call_id} testId="recent-call-badge" />
                        )}
                        {tx.distribution && (
                          <Tooltip
                            label={describeDistribution(tx.distribution, currency)}
                            className="cursor-pointer"
                          >
                            <span data-testid="recent-distributed-badge" className="ui-chip">
                              <span className="material-symbols-outlined" aria-hidden>splitscreen</span>
                              Distributed
                            </span>
                          </Tooltip>
                        )}
                      </div>
                    </div>
                    <p
                      className={`ui-num text-[14px] font-medium ${isExpense ? "text-on-surface" : "text-primary"}`}
                    >
                      {amount}
                    </p>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <div className="flex min-w-0 flex-col gap-6">
          <NextDuesCard refreshKey={refreshTick} />
          <StreakCard refreshKey={refreshTick} />
          <WeeklyGoalCard refreshKey={refreshTick} />
          <InsightsFeedCard refreshKey={refreshTick} limit={2} />
          <BudgetProgressCard refreshKey={refreshTick} />
        </div>
      </div>
    </div>
  );
}
