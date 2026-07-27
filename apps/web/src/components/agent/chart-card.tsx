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
      <ul className="flex flex-col gap-2">
        {items.map((item) => {
          const pct = max > 0 ? (item.amount / max) * 100 : 0;
          return (
            <li key={item.category} className="flex items-center gap-3">
              <div className="w-32 shrink-0 text-body-small text-on-surface truncate">
                {item.category}
              </div>
              <div className="flex-1 h-3 bg-surface-container-high rounded-full overflow-hidden">
                <div
                  className="h-full bg-primary rounded-full transition-all"
                  style={{ width: `${pct}%` }}
                />
              </div>
              <div className="shrink-0 text-right tabular-nums">
                <div className="text-body-small text-on-surface">
                  {formatCurrency(item.amount, currency)}
                </div>
                <div className="text-label-small text-on-surface-variant">
                  {item.percentage.toFixed(1)}%
                </div>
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
        <>
          {(["expense", "income", "net"] as TrendView[]).map((v) => (
            <button
              key={v}
              type="button"
              onClick={() => setView(v)}
              className={`text-label-small px-2 py-0.5 rounded-full transition-colors ${
                v === view
                  ? "bg-primary text-on-primary"
                  : "bg-surface-container-high text-on-surface-variant hover:text-on-surface"
              }`}
            >
              {TREND_LABEL[v]}
            </button>
          ))}
        </>
      }
    >
      <div className="flex items-end gap-2 h-32">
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
                  className={`w-full rounded-t-md transition-all ${
                    positive ? "bg-primary" : "bg-error"
                  }`}
                  style={{ height: `${pct}%` }}
                  aria-label={`${point.month}: ${value}`}
                />
              </div>
              <span className="text-label-small text-on-surface-variant truncate w-full text-center">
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
    <div className="rounded-2xl border border-outline-variant bg-surface-container overflow-hidden">
      <header className="px-4 pt-3 pb-2 flex items-center gap-2">
        <span
          className="material-symbols-outlined text-base text-primary"
          aria-hidden
        >
          insights
        </span>
        <div className="flex-1 min-w-0">
          <h3 className="text-title-small font-medium truncate">{title}</h3>
          <p className="text-label-small text-on-surface-variant tabular-nums">
            Total: {formatCurrency(total, currency)}
          </p>
        </div>
        {chips ? <div className="flex gap-1 shrink-0">{chips}</div> : null}
      </header>
      <div className="px-4 pb-4">{children}</div>
    </div>
  );
}

function EmptyChart({ label }: { label: string }) {
  return (
    <div className="rounded-2xl border border-outline-variant bg-surface-container px-4 py-6 text-body-small text-on-surface-variant text-center">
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
