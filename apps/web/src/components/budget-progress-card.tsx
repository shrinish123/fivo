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
      <section data-testid="budget-card-loading" className="ui-panel">
        <div className="ui-panel-header">
          <h2 className="ui-panel-title">Monthly budget</h2>
        </div>
        <p className="ui-meta px-4 py-4">Loading budget…</p>
      </section>
    );
  }
  if (error) {
    return (
      <section className="ui-panel">
        <div className="ui-panel-header">
          <h2 className="ui-panel-title">Monthly budget</h2>
        </div>
        <p className="px-4 py-4 text-[13px] text-error">{error}</p>
      </section>
    );
  }
  if (!data || !data.has_budget) {
    return (
      <section data-testid="budget-card-empty" className="ui-panel">
        <div className="ui-panel-header">
          <h2 className="ui-panel-title">Monthly budget</h2>
        </div>
        <p className="ui-meta px-4 py-4">
          No monthly budget yet — set one from Settings to track your spend
          against a target.
        </p>
      </section>
    );
  }

  const pct = Math.min(100, Math.max(0, data.utilization_pct));
  const over = data.utilization_pct > 100;

  return (
    <section data-testid="budget-card" className="ui-panel">
      <div className="ui-panel-header">
        <h2 className="ui-panel-title">Monthly budget</h2>
        <span
          className={`ui-chip ui-num ${over ? "!border-error/40 !text-error" : ""}`}
        >
          {data.utilization_pct.toFixed(0)}% used
        </span>
      </div>
      <div className="px-4 py-4">
        <div className="flex items-baseline gap-2">
          <span className="ui-num text-[22px] font-semibold tracking-[-0.02em]">
            {formatCurrency(data.spent, data.currency)}
          </span>
          <span className="ui-meta ui-num">
            of {formatCurrency(data.amount, data.currency)}
          </span>
        </div>
        <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-surface-container-high">
          <div
            data-testid="budget-bar"
            className={`h-full ${over ? "bg-error" : "bg-primary"} transition-all duration-500`}
            style={{ width: `${pct}%` }}
          />
        </div>
        <p className="ui-meta ui-num mt-2">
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
      </div>
    </section>
  );
}
