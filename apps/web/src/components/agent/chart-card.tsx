"use client";

/**
 * Inline chart card.
 *
 * Two tool shapes feed this component:
 *
 *   1. category_breakdown → horizontal bar list (best for categorical
 *      data where labels are long). Items already arrive sorted by
 *      amount desc with a percentage field.
 *
 *   2. spending_trend → vertical bars per month, with a chip swap between
 *      Expense / Income / Net.
 *
 * No chart library. Plain SVG/CSS bars so the visual + Tailwind tokens
 * line up with the rest of the agent surface.
 */
import { useMemo, useState } from "react";

import { useUser } from "@/components/user-provider";

type CategoryItem = {
  category: string;
  amount: number;
  percentage: number;
};

type TrendPoint = {
  month: string;
  income: number;
  expense: number;
  net: number;
};

interface CategoryPayload {
  items: CategoryItem[];
  total: number;
  transaction_type: string;
}

interface TrendPayload {
  points: TrendPoint[];
  count: number;
}

export function ChartCard({
  toolName,
  data,
}: {
  toolName: string;
  data: Record<string, unknown>;
}) {
  if (toolName === "category_breakdown") {
    return (
      <CategoryBreakdownChart payload={data as unknown as CategoryPayload} />
    );
  }
  if (toolName === "spending_trend") {
    return <SpendingTrendChart payload={data as unknown as TrendPayload} />;
  }
  return null;
}

// --- category breakdown ----------------------------------------------------

function CategoryBreakdownChart({ payload }: { payload: CategoryPayload }) {
  const { items = [], total = 0, transaction_type } = payload;
  const { user } = useUser();
  const currency = user?.preferred_currency ?? "";
  const max = useMemo(
    () => items.reduce((m, i) => Math.max(m, i.amount), 0),
    [items],
  );
  if (items.length === 0) {
    return <EmptyChart label={`No ${transaction_type} in this window.`} />;
  }
  return (
    <ChartShell
      title={`${transaction_type === "income" ? "Income" : "Spending"} by category`}
      total={total}
      currency={currency}
    >
      <ul className="flex flex-col gap-2.5">
        {items.map((item) => {
          const pct = max > 0 ? (item.amount / max) * 100 : 0;
          return (
            <li key={item.category} className="flex items-center gap-3">
              <div className="w-32 shrink-0 truncate text-[13px] text-on-surface">
                {item.category}
              </div>
              <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface-container-high">
                <div
                  className="h-full rounded-full bg-primary transition-all"
                  style={{ width: `${pct}%` }}
                />
              </div>
              <div className="ui-num flex w-28 shrink-0 items-baseline justify-end gap-2">
                <span className="text-[13px] text-on-surface">
                  {formatCurrency(item.amount, currency)}
                </span>
                <span className="ui-meta w-10 text-right text-[12px]">
                  {item.percentage.toFixed(1)}%
                </span>
              </div>
            </li>
          );
        })}
      </ul>
    </ChartShell>
  );
}

// --- spending trend --------------------------------------------------------

type TrendView = "expense" | "income" | "net";
const TREND_LABEL: Record<TrendView, string> = {
  expense: "Expense",
  income: "Income",
  net: "Net",
};

function SpendingTrendChart({ payload }: { payload: TrendPayload }) {
  const { points = [] } = payload;
  const { user } = useUser();
  const currency = user?.preferred_currency ?? "";
  const [view, setView] = useState<TrendView>("expense");

  if (points.length === 0) {
    return <EmptyChart label="No spending in this window." />;
  }

  const values = points.map((p) => p[view]);
  const max = Math.max(...values.map((v) => Math.abs(v)), 1);
  const total = values.reduce((sum, v) => sum + v, 0);

  return (
    <ChartShell
      title={`${TREND_LABEL[view]} trend`}
      total={total}
      currency={currency}
      chips={
        <div className="flex">
          {(["expense", "income", "net"] as TrendView[]).map((v, i) => (
            <button
              key={v}
              type="button"
              onClick={() => setView(v)}
              aria-pressed={v === view}
              className={`ui-btn ui-btn-secondary ui-btn-sm ${
                i === 0
                  ? "rounded-r-none"
                  : i === 2
                    ? "-ml-px rounded-l-none"
                    : "-ml-px rounded-none"
              } ${
                v === view
                  ? "bg-surface-container-high text-on-surface"
                  : "text-on-surface-variant"
              }`}
            >
              {TREND_LABEL[v]}
            </button>
          ))}
        </div>
      }
    >
      <div className="flex h-32 items-end gap-2">
        {points.map((point) => {
          const value = point[view];
          const pct = max > 0 ? (Math.abs(value) / max) * 100 : 0;
          const positive = view === "net" ? value >= 0 : true;
          return (
            <div
              key={point.month}
              className="flex-1 flex flex-col items-center gap-1 min-w-0"
            >
              <div className="flex-1 w-full flex items-end">
                <div
                  className={`w-full rounded-t-sm transition-all ${
                    positive ? "bg-primary" : "bg-error"
                  }`}
                  style={{ height: `${pct}%` }}
                  aria-label={`${point.month}: ${value}`}
                />
              </div>
              <span className="ui-meta ui-num w-full truncate text-center text-[12px]">
                {point.month.slice(5)}
              </span>
            </div>
          );
        })}
      </div>
    </ChartShell>
  );
}

// --- shared chrome ---------------------------------------------------------

function ChartShell({
  title,
  total,
  currency,
  chips,
  children,
}: {
  title: string;
  total: number;
  currency: string;
  chips?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className="ui-panel overflow-hidden">
      <div className="ui-panel-header">
        <div className="flex min-w-0 items-baseline gap-2">
          <h3 className="ui-panel-title truncate">{title}</h3>
          <span className="ui-meta ui-num shrink-0">
            Total: {formatCurrency(total, currency)}
          </span>
        </div>
        {chips ? <div className="shrink-0">{chips}</div> : null}
      </div>
      <div className="px-4 py-4">{children}</div>
    </div>
  );
}

function EmptyChart({ label }: { label: string }) {
  return (
    <div className="ui-panel ui-meta px-4 py-6 text-center">
      {label}
    </div>
  );
}

function formatCurrency(amount: number, currency: string): string {
  const fmt = currency
    ? new Intl.NumberFormat(undefined, {
        style: "currency",
        currency,
        maximumFractionDigits: 0,
      })
    : new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
  try {
    return fmt.format(amount);
  } catch {
    return amount.toFixed(0);
  }
}
