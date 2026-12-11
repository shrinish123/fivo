"use client";

import { getAccountsSummary, getMonthlySummary, getRecentTransactions } from "@fivo/api";
import Link from "next/link";
import { useCallback, useState } from "react";

import { CallBadge } from "@/components/call-badge";
import { DemoGuide } from "@/components/demo-guide";
import { NextDuesCard } from "@/components/next-dues-card";
import { TodayCard } from "@/components/today-card";
import { WeeklyGoalCard } from "@/components/weekly-goal-card";
import { InsightsFeedCard } from "@/components/insights-feed-card";
import { MonthSummaryCard } from "@/components/month-summary-card";
import { OnboardingModal } from "@/components/onboarding-modal";
import { PageHeader } from "@/components/page-header";
import { Tooltip } from "@/components/tooltip";
import { useUser } from "@/components/user-provider";
import { useVoice } from "@/components/voice-provider";
import { useApi } from "@/hooks/use-api";
import {
  describeDistribution,
  formatCurrency,
  formatExact,
  pickIcon,
  relativeTime,
} from "@/lib/format";

export default function DashboardHome() {
  const { refreshTick: voiceTick } = useVoice();
  // The Today card also asks for a refresh: when a call settles, when the
  // tab comes back, when the day rolls over. Everything on Home then asks
  // again together, so the cards never disagree about the same money.
  const [staleTick, setStaleTick] = useState(0);
  const refreshAll = useCallback(() => setStaleTick((t) => t + 1), []);
  const refreshTick = voiceTick + staleTick;
  const { user } = useUser();
  const timezone = user?.timezone || undefined;
  const summary = useApi(() => getAccountsSummary(), [refreshTick]);
  const recent = useApi(() => getRecentTransactions(8), [refreshTick]);

  // The server's own totals for the month the user is in: completed
  // transactions, a spread-out purchase by this month's share. The same
  // figures as the mobile home and the budget bars. (This used to add up
  // a list of the month's transactions, which stops at 100 and counted
  // pending ones and a spread-out purchase in full.)
  const month = useApi(() => getMonthlySummary(), [refreshTick]);

  const currency = summary.data?.currency ?? "USD";

  const greeting = (() => {
    const h = new Date().getHours();
    return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  })();

  return (
    <div className="mx-auto max-w-6xl">
      <OnboardingModal />

      <PageHeader
        title={`${greeting}${user?.first_name ? `, ${user.first_name}` : ""}`}
        description="Where your money stands this month."
      />

      <DemoGuide />

      <TodayCard refreshKey={refreshTick} onStale={refreshAll} />

      {/* The month at a glance, and what Fivo noticed about it, side by side.
          With nothing noticed the insights card renders nothing, and the
          month takes the whole row. */}
      <div className="mb-6 grid grid-cols-1 gap-6 lg:grid-cols-2 lg:[&>*:only-child]:col-span-2">
        <MonthSummaryCard
          refreshKey={refreshTick}
          balance={{ value: summary.data?.total_balance ?? null, loading: summary.loading }}
          income={{ value: month.data?.income ?? null, loading: month.loading }}
        />
        <InsightsFeedCard refreshKey={refreshTick} limit={2} />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        {/* Recent activity */}
        <section className="ui-panel min-w-0">
          <div className="ui-panel-header">
            <h2 className="ui-panel-title">Recent activity</h2>
            <Link href="/app/transactions" className="ui-btn ui-btn-ghost ui-btn-sm">
              View all
            </Link>
          </div>
          {/* Home refreshes itself (a call settling, the tab coming back): the
              list stays up while it re-loads, and if a refresh fails. */}
          {recent.loading && !recent.data ? (
            <p className="ui-meta px-4 py-6">Loading…</p>
          ) : recent.error && !recent.data ? (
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
          <WeeklyGoalCard refreshKey={refreshTick} />
        </div>
      </div>
    </div>
  );
}
