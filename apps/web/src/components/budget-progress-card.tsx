"use client";

import { getOverallBudgetProgress } from "@fivo/api";

import { useApi } from "@/hooks/use-api";
import { formatCurrency } from "@/lib/format";

interface Props {
  /** Bump to force-refetch (e.g. after a voice command creates a txn). */
  refreshKey?: number;
}

export function BudgetProgressCard({ refreshKey = 0 }: Props) {
  const { data, loading, error } = useApi(
    () => getOverallBudgetProgress(),
    [refreshKey],
  );

  if (loading) {
    return (
      <section
        data-testid="budget-card-loading"
        className="bg-surface-container rounded-[1.5rem] p-6"
      >
        <p className="text-sm text-on-surface-variant">Loading budget…</p>
      </section>
    );
  }
  if (error) {
    return (
      <section className="bg-surface-container rounded-[1.5rem] p-6">
        <p className="text-sm text-error">{error}</p>
      </section>
    );
  }
  if (!data || !data.has_budget) {
    return (
      <section
        data-testid="budget-card-empty"
        className="bg-surface-container rounded-[1.5rem] p-6 border border-dashed border-outline-variant/50"
      >
        <p className="text-xs uppercase font-bold tracking-widest text-on-surface-variant mb-1">
          Monthly Budget
        </p>
        <p className="text-sm text-on-surface-variant">
          No monthly budget yet — set one from Settings to track your spend
          against a target.
        </p>
      </section>
    );
  }

  const pct = Math.min(100, Math.max(0, data.utilization_pct));
  const over = data.utilization_pct > 100;

  return (
    <section
      data-testid="budget-card"
      className="bg-surface-container rounded-[1.5rem] p-6"
    >
      <div className="flex items-baseline justify-between mb-3">
        <p className="text-xs uppercase font-bold tracking-widest text-on-surface-variant">
          Monthly Budget
        </p>
        <p
          className={`text-xs font-semibold ${over ? "text-error" : "text-on-surface-variant"}`}
        >
          {data.utilization_pct.toFixed(0)}% used
        </p>
      </div>
      <div className="flex items-baseline gap-3 mb-4">
        <span className="text-3xl font-headline font-bold tabular-nums">
          {formatCurrency(data.spent, data.currency)}
        </span>
        <span className="text-sm text-on-surface-variant tabular-nums">
          of {formatCurrency(data.amount, data.currency)}
        </span>
      </div>
      <div className="w-full h-2 rounded-full bg-surface-container-high overflow-hidden">
        <div
          data-testid="budget-bar"
          className={`h-full ${over ? "bg-error" : "bg-primary"} transition-all duration-500`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <p className="text-[10px] text-on-surface-variant mt-2">
        {over ? (
          <>
            Over by {formatCurrency(Math.abs(data.remaining), data.currency)} —
            ease up for the rest of the month.
          </>
        ) : (
          <>
            {formatCurrency(data.remaining, data.currency)} remaining this
            month
          </>
        )}
      </p>
    </section>
  );
}
