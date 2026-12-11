"use client";

import { getWeeklyGoal, type WeeklyGoalResponse } from "@fivo/api";
import Link from "next/link";
import { useEffect, useState } from "react";

import { useUser } from "@/components/user-provider";
import { formatCurrency } from "@/lib/format";

/**
 * The goal set on the latest weekly review and how it's going. `refreshKey`
 * re-reads it (e.g. after a review call ends); `showEmpty` invites a review
 * when there's no goal.
 */
export function WeeklyGoalCard({
  refreshKey = 0,
  showEmpty = true,
}: {
  refreshKey?: number;
  showEmpty?: boolean;
}) {
  const { user } = useUser();
  const currency = user?.preferred_currency ?? "INR";
  const [goal, setGoal] = useState<WeeklyGoalResponse | null | undefined>(undefined);

  useEffect(() => {
    let alive = true;
    getWeeklyGoal()
      .then((g) => alive && setGoal(g))
      // A refresh that fails keeps the goal that was showing.
      .catch(() => alive && setGoal((shown) => (shown === undefined ? null : shown)));
    return () => {
      alive = false;
    };
  }, [refreshKey]);

  if (goal === undefined) return null;
  if (goal === null) {
    if (!showEmpty) return null;
    return (
      <section data-testid="weekly-goal-empty" className="ui-panel">
        <div className="ui-panel-header">
          <h2 className="ui-panel-title">Weekly goal</h2>
        </div>
        <div className="flex flex-col gap-3 px-4 py-4">
          <p className="ui-meta">
            No goal yet. On a weekly review Fivo looks back at your week with you and helps you set
            one.
          </p>
          <Link href="/talk?kind=review" className="ui-btn ui-btn-secondary ui-btn-sm w-fit">
            Start a weekly review
          </Link>
        </div>
      </section>
    );
  }

  const pct = goal.amount > 0 ? Math.min(100, Math.round((goal.spent / goal.amount) * 100)) : 0;
  const status = goal.is_upcoming
    ? "Starts tomorrow"
    : goal.is_over
      ? `Over by ${formatCurrency(goal.spent - goal.amount, currency)}`
      : `${formatCurrency(goal.left, currency)} left · ${goal.days_left} day${goal.days_left === 1 ? "" : "s"} to go`;

  return (
    <section data-testid="weekly-goal" className="ui-panel">
      <div className="ui-panel-header">
        <h2 className="ui-panel-title">Weekly goal</h2>
        <span className={`ui-chip ${goal.is_over ? "!border-error/40 !text-error" : ""}`}>
          {goal.is_upcoming ? "Next 7 days" : `${pct}% used`}
        </span>
      </div>
      <div className="flex flex-col gap-2 px-4 py-4">
        <p className="text-[14px] font-medium text-on-surface first-letter:uppercase">
          {goal.category ?? "Total spending"} under {formatCurrency(goal.amount, currency)}
        </p>
        <div className="h-1.5 overflow-hidden rounded-full bg-surface-container-high">
          <div
            className={`h-full rounded-full ${goal.is_over ? "bg-error" : "bg-primary"}`}
            style={{ width: `${pct}%` }}
          />
        </div>
        <p className={`ui-meta ui-num ${goal.is_over ? "!text-error" : ""}`}>
          {goal.is_upcoming
            ? status
            : `${formatCurrency(goal.spent, currency)} spent · ${status}`}
        </p>
        <p className="ui-meta">Fivo checks in on it in your daily calls.</p>
      </div>
    </section>
  );
}
