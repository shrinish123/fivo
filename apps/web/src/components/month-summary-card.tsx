"use client";

import { getDailySpend } from "@fivo/api";
import Link from "next/link";

import { useApi } from "@/hooks/use-api";
import { formatCurrency } from "@/lib/format";

/** A figure from another request: its value, or still loading, or failed. */
type Figure = { value: number | null; loading: boolean };

type Props = {
  refreshKey: number;
  balance: Figure;
  income: Figure;
};

/**
 * Home's "This month", kept to a glance: what's gone out, one bar against
 * the monthly budget (with a tick where today falls in the month, so being
 * ahead of or behind it shows without words), and one line saying what's
 * left per day. The day-by-day chart lives on Analytics.
 */
export function MonthSummaryCard({ refreshKey, balance, income }: Props) {
  const daily = useApi(() => getDailySpend(), [refreshKey]);
  const data = daily.data;

  if (daily.loading && !data) {
    return (
      <section className="ui-panel">
        <div className="ui-panel-header">
          <h2 className="ui-panel-title">This month</h2>
        </div>
        <div className="m-4 h-20 animate-pulse rounded bg-surface-container-high" />
      </section>
    );
  }
  // Only with nothing to show: a refresh that fails keeps the last figures.
  if (!data) {
    return (
      <section className="ui-panel">
        <div className="ui-panel-header">
          <h2 className="ui-panel-title">This month</h2>
        </div>
        <p className="px-4 py-6 text-[13px] text-error">{daily.error ?? "Couldn't load this month."}</p>
      </section>
    );
  }

  const whole = (n: number) => formatCurrency(Math.round(n), data.currency).replace(/\.00$/, "");
  const figure = (f: Figure) => (f.value != null ? whole(f.value) : f.loading ? "…" : "—");
  const days = data.spend.length;
  const todayIdx = data.today ? Number(data.today.slice(8, 10)) - 1 : days - 1;
  // The whole month's spending, expenses dated later this month included,
  // so it agrees with the budget bars and the agent.
  const spent = data.spend.reduce((a, v) => a + v, 0);
  const budget = data.budget;
  const daysLeft = days - todayIdx; // today included

  return (
    <section data-testid="month-summary" className="ui-panel flex flex-col">
      <div className="ui-panel-header">
        <h2 className="ui-panel-title">This month</h2>
        <span className="ui-meta">{monthName(data.month)}</span>
      </div>
      <div className="flex flex-1 flex-col px-4 py-4">
        <p className="flex flex-wrap items-baseline gap-x-2">
          <span
            data-testid="month-spent"
            className="ui-num text-[30px] font-semibold leading-none tracking-[-0.03em] text-on-surface"
          >
            {whole(spent)}
          </span>
          <span className="ui-meta ui-num">
            {budget != null ? `spent of ${whole(budget)}` : "spent"}
          </span>
        </p>

        {budget != null ? (
          <>
            <BudgetBar spent={spent} budget={budget} monthShare={(todayIdx + 1) / days} />
            <p data-testid="month-left" className="ui-num mt-2 text-[13.5px] text-on-surface">
              {spent > budget
                ? `${whole(spent - budget)} over budget`
                : daysLeft > 1
                  ? `${whole((budget - spent) / daysLeft)} a day for the next ${daysLeft} days`
                  : `${whole(budget - spent)} left for today`}
            </p>
          </>
        ) : (
          <p className="ui-meta mt-3">
            {data.budget_starts_on ? (
              <>Your monthly budget starts on {longDate(data.budget_starts_on)}.</>
            ) : (
              <>
                No monthly budget yet.{" "}
                <Link href="/app/agent/" className="underline underline-offset-2">
                  Ask the agent
                </Link>{" "}
                to set one.
              </>
            )}
          </p>
        )}

        <p className="ui-meta ui-num mt-auto pt-4">
          Balance {figure(balance)} · Income {figure(income)}
        </p>
      </div>
    </section>
  );
}

/** Spent against the budget, with a tick at today's share of the month:
 *  a fill past the tick is spending ahead of the month. */
function BudgetBar({ spent, budget, monthShare }: { spent: number; budget: number; monthShare: number }) {
  const share = budget > 0 ? spent / budget : 1;
  const fill = Math.min(1, share);
  // Budget state: over it, ahead of the month's pace, or fine.
  const color =
    share > 1
      ? "var(--color-budget-over, var(--color-error))"
      : share > monthShare + 0.05
        ? "var(--color-budget-warn, var(--color-chart-spend))"
        : "var(--color-budget-ok, var(--color-chart-spend))";
  return (
    <div
      role="meter"
      aria-label="Spent of the monthly budget"
      aria-valuemin={0}
      aria-valuemax={Math.round(budget)}
      aria-valuenow={Math.round(Math.min(spent, budget))}
      className="relative mt-3 h-2 rounded-full bg-surface-container-high"
    >
      <div
        data-testid="month-bar-fill"
        className="h-full rounded-full"
        style={{ width: `${fill * 100}%`, background: color }}
      />
      <div
        data-testid="month-bar-today"
        title="Today"
        aria-hidden
        className="absolute -top-1 h-4 w-0.5 rounded bg-on-surface-variant"
        style={{ left: `calc(${monthShare * 100}% - 1px)` }}
      />
    </div>
  );
}

function monthName(month: string): string {
  const [y, m] = month.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString("en-US", { month: "long", timeZone: "UTC" });
}

function longDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    timeZone: "UTC",
  });
}
