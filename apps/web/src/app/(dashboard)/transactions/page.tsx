"use client";

import {
  ApiError,
  downloadTransactionsCsv,
  getAccountsSummary,
  listCategories,
  listTransactions,
  type TransactionResponse,
} from "@fivo/api";
import { useState } from "react";

import { InsightsFeedCard } from "@/components/insights-feed-card";
import { useVoice } from "@/components/voice-provider";
import { useApi } from "@/hooks/use-api";
import { formatCurrency, pickIcon } from "@/lib/format";

const ALL_FILTER_ID = "all";
const DEFAULT_CATEGORY_LIMIT = 4;

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString(undefined, {
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

interface Filters {
  q: string;
  date_from: string;
  date_to: string;
  amount_min: string;
  amount_max: string;
  transaction_type: "" | "expense" | "income";
  payment_method:
    | ""
    | "upi"
    | "card"
    | "bank_transfer"
    | "cash"
    | "wallet";
  status: "" | "completed" | "pending" | "failed" | "cancelled";
  sort_by: "occurred_at" | "amount" | "merchant_name";
  sort_order: "asc" | "desc";
}

const EMPTY_FILTERS: Filters = {
  q: "",
  date_from: "",
  date_to: "",
  amount_min: "",
  amount_max: "",
  transaction_type: "",
  payment_method: "",
  status: "",
  sort_by: "occurred_at",
  sort_order: "desc",
};

function activeFilterCount(f: Filters): number {
  let n = 0;
  if (f.q.trim()) n++;
  if (f.date_from) n++;
  if (f.date_to) n++;
  if (f.amount_min) n++;
  if (f.amount_max) n++;
  if (f.transaction_type) n++;
  if (f.payment_method) n++;
  if (f.status) n++;
  return n;
}

export default function TransactionsPage() {
  const [activeFilter, setActiveFilter] = useState<string>(ALL_FILTER_ID);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);

  const { refreshTick } = useVoice();
  const summary = useApi(() => getAccountsSummary(), [refreshTick]);
  const categories = useApi(() => listCategories());

  const categoryParam =
    activeFilter === ALL_FILTER_ID ? undefined : activeFilter;

  // Re-fetch when filter values change. JSON-stringify keeps `useApi` happy
  // with a primitive dep instead of an object identity.
  const filtersKey = JSON.stringify(filters);
  const txList = useApi(
    () =>
      listTransactions({
        group_by: "date",
        per_page: 50,
        category_id: categoryParam,
        q: filters.q.trim() || undefined,
        date_from: filters.date_from || undefined,
        date_to: filters.date_to || undefined,
        amount_min: filters.amount_min
          ? Number(filters.amount_min)
          : undefined,
        amount_max: filters.amount_max
          ? Number(filters.amount_max)
          : undefined,
        transaction_type: filters.transaction_type || undefined,
        payment_method: filters.payment_method || undefined,
        status: filters.status || undefined,
        sort_by: filters.sort_by,
        sort_order: filters.sort_order,
      }),
    [categoryParam, filtersKey, refreshTick],
  );
  const filterCount = activeFilterCount(filters);

  const currency = summary.data?.currency ?? "USD";

  const filterCategories =
    categories.data
      ?.filter((c) => c.is_default)
      .slice(0, DEFAULT_CATEGORY_LIMIT) ?? [];

  const groups = txList.data?.groups ?? [];
  const isEmpty = !txList.loading && !txList.error && groups.length === 0;

  return (
    <div className="max-w-6xl mx-auto">
      {/* Header */}
      <section className="mb-12">
        <h2 className="text-5xl font-extrabold font-headline text-on-surface mb-2 tracking-tight">
          History
        </h2>
        <p className="text-on-surface-variant text-lg">
          Your financial footprint across the digital landscape.
        </p>
      </section>

      {/* Filters */}
      <section className="mb-10 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <button
            key={ALL_FILTER_ID}
            onClick={() => setActiveFilter(ALL_FILTER_ID)}
            className={`px-6 py-2.5 rounded-full font-medium text-sm transition-all cursor-pointer ${
              activeFilter === ALL_FILTER_ID
                ? "bg-primary text-on-primary font-semibold shadow-lg shadow-primary/20"
                : "bg-surface-container-low text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
            }`}
          >
            All
          </button>
          {filterCategories.map((cat) => (
            <button
              key={cat.id}
              onClick={() => setActiveFilter(cat.id)}
              className={`px-6 py-2.5 rounded-full font-medium text-sm transition-all cursor-pointer ${
                activeFilter === cat.id
                  ? "bg-primary text-on-primary font-semibold shadow-lg shadow-primary/20"
                  : "bg-surface-container-low text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
              }`}
            >
              {cat.name}
            </button>
          ))}
        </div>
        <button
          onClick={() => setAdvancedOpen((o) => !o)}
          data-testid="tx-advanced-toggle"
          className={`flex items-center gap-2 px-4 py-2.5 rounded-xl border transition-all cursor-pointer ${
            advancedOpen || filterCount > 0
              ? "bg-primary/10 border-primary/40 text-primary"
              : "border-outline-variant/30 text-on-surface-variant hover:bg-surface-container-low"
          }`}
        >
          <span className="material-symbols-outlined text-sm">filter_list</span>
          <span className="text-sm font-medium">Advanced Filters</span>
          {filterCount > 0 && (
            <span
              data-testid="tx-filter-count"
              className="inline-flex items-center justify-center bg-primary text-on-primary text-[10px] font-bold rounded-full min-w-[18px] h-[18px] px-1"
            >
              {filterCount}
            </span>
          )}
        </button>
      </section>

      {/* Advanced filter panel */}
      {advancedOpen && (
        <section
          data-testid="tx-advanced-panel"
          className="bg-surface-container rounded-xl p-6 border border-outline-variant/40"
        >
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            <FilterField label="Search">
              <input
                type="text"
                value={filters.q}
                onChange={(e) =>
                  setFilters({ ...filters, q: e.target.value })
                }
                placeholder="Merchant or description…"
                data-testid="tx-filter-q"
                className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-3 py-2 text-on-surface focus:ring-2 focus:ring-primary/40 outline-none text-sm"
              />
            </FilterField>
            <FilterField label="Type">
              <select
                value={filters.transaction_type}
                onChange={(e) =>
                  setFilters({
                    ...filters,
                    transaction_type: e.target.value as Filters["transaction_type"],
                  })
                }
                data-testid="tx-filter-type"
                className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-3 py-2 text-on-surface text-sm"
              >
                <option value="">Any</option>
                <option value="expense">Expense</option>
                <option value="income">Income</option>
              </select>
            </FilterField>
            <FilterField label="Payment method">
              <select
                value={filters.payment_method}
                onChange={(e) =>
                  setFilters({
                    ...filters,
                    payment_method: e.target.value as Filters["payment_method"],
                  })
                }
                data-testid="tx-filter-payment"
                className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-3 py-2 text-on-surface text-sm"
              >
                <option value="">Any</option>
                <option value="card">Card</option>
                <option value="cash">Cash</option>
                <option value="upi">UPI</option>
                <option value="bank_transfer">Bank transfer</option>
                <option value="wallet">Wallet</option>
              </select>
            </FilterField>
            <FilterField label="From">
              <input
                type="date"
                value={filters.date_from}
                onChange={(e) =>
                  setFilters({ ...filters, date_from: e.target.value })
                }
                data-testid="tx-filter-date-from"
                className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-3 py-2 text-on-surface text-sm"
              />
            </FilterField>
            <FilterField label="To">
              <input
                type="date"
                value={filters.date_to}
                onChange={(e) =>
                  setFilters({ ...filters, date_to: e.target.value })
                }
                data-testid="tx-filter-date-to"
                className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-3 py-2 text-on-surface text-sm"
              />
            </FilterField>
            <FilterField label="Status">
              <select
                value={filters.status}
                onChange={(e) =>
                  setFilters({
                    ...filters,
                    status: e.target.value as Filters["status"],
                  })
                }
                data-testid="tx-filter-status"
                className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-3 py-2 text-on-surface text-sm"
              >
                <option value="">Any</option>
                <option value="completed">Completed</option>
                <option value="pending">Pending</option>
                <option value="failed">Failed</option>
                <option value="cancelled">Cancelled</option>
              </select>
            </FilterField>
            <FilterField label="Min amount">
              <input
                type="number"
                inputMode="decimal"
                min="0"
                step="0.01"
                value={filters.amount_min}
                onChange={(e) =>
                  setFilters({ ...filters, amount_min: e.target.value })
                }
                data-testid="tx-filter-amount-min"
                className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-3 py-2 text-on-surface tabular-nums text-sm"
              />
            </FilterField>
            <FilterField label="Max amount">
              <input
                type="number"
                inputMode="decimal"
                min="0"
                step="0.01"
                value={filters.amount_max}
                onChange={(e) =>
                  setFilters({ ...filters, amount_max: e.target.value })
                }
                data-testid="tx-filter-amount-max"
                className="w-full bg-surface-container-high border border-outline-variant/50 rounded-lg px-3 py-2 text-on-surface tabular-nums text-sm"
              />
            </FilterField>
            <FilterField label="Sort by">
              <div className="flex gap-2">
                <select
                  value={filters.sort_by}
                  onChange={(e) =>
                    setFilters({
                      ...filters,
                      sort_by: e.target.value as Filters["sort_by"],
                    })
                  }
                  data-testid="tx-filter-sort-by"
                  className="flex-1 bg-surface-container-high border border-outline-variant/50 rounded-lg px-3 py-2 text-on-surface text-sm"
                >
                  <option value="occurred_at">Date</option>
                  <option value="amount">Amount</option>
                  <option value="merchant_name">Merchant</option>
                </select>
                <button
                  type="button"
                  onClick={() =>
                    setFilters({
                      ...filters,
                      sort_order:
                        filters.sort_order === "asc" ? "desc" : "asc",
                    })
                  }
                  data-testid="tx-filter-sort-order"
                  className="px-3 rounded-lg bg-surface-container-high border border-outline-variant/50 text-on-surface text-sm"
                  title={
                    filters.sort_order === "asc" ? "Ascending" : "Descending"
                  }
                >
                  <span className="material-symbols-outlined text-base">
                    {filters.sort_order === "asc"
                      ? "arrow_upward"
                      : "arrow_downward"}
                  </span>
                </button>
              </div>
            </FilterField>
          </div>

          {filterCount > 0 && (
            <div className="flex justify-end mt-4">
              <button
                type="button"
                onClick={() => setFilters(EMPTY_FILTERS)}
                data-testid="tx-filter-clear"
                className="text-xs uppercase font-bold tracking-widest text-on-surface-variant hover:text-error transition"
              >
                Clear all filters
              </button>
            </div>
          )}
        </section>
      )}

      {/* Transaction List */}
      <div className="space-y-12">
        {txList.loading ? (
          <div className="p-10 text-center text-on-surface-variant text-sm">
            Loading…
          </div>
        ) : txList.error ? (
          <div className="p-10 text-center text-error text-sm">
            {txList.error}
          </div>
        ) : isEmpty ? (
          <div className="p-12 text-center">
            <span className="material-symbols-outlined text-outline text-4xl mb-3 block">
              receipt_long
            </span>
            <p className="text-on-surface font-medium mb-1">
              No transactions yet
            </p>
            <p className="text-on-surface-variant text-sm">
              Your activity will show up here once you log your first
              transaction.
            </p>
          </div>
        ) : (
          groups.map((group) => (
            <TransactionGroup
              key={group.date}
              label={group.label}
              transactions={group.transactions}
              currency={currency}
            />
          ))
        )}
      </div>

      {/* Footer row — real AI insight on the left, working CSV export on
          the right. The "Coming soon" placeholder used to live here. */}
      <div className="mt-16 grid grid-cols-12 gap-6">
        <div className="col-span-12 lg:col-span-8">
          <InsightsFeedCard refreshKey={refreshTick} limit={2} />
        </div>
        <div className="col-span-12 lg:col-span-4 p-8 rounded-3xl bg-surface-container-highest flex flex-col justify-center items-center text-center border border-outline-variant/40">
          <div className="w-16 h-16 rounded-full bg-primary/10 flex items-center justify-center mb-6">
            <span className="material-symbols-outlined text-primary text-3xl">
              download
            </span>
          </div>
          <h4 className="text-xl font-bold font-headline mb-2">
            Export Statements
          </h4>
          <p className="text-on-surface-variant text-sm mb-6 px-4">
            Download the transactions matching your current filters as CSV.
          </p>
          <button
            type="button"
            disabled={exporting}
            data-testid="tx-export-csv"
            onClick={async () => {
              setExportError(null);
              setExporting(true);
              try {
                await downloadTransactionsCsv({
                  date_from: filters.date_from || undefined,
                  date_to: filters.date_to || undefined,
                });
              } catch (err) {
                setExportError(
                  err instanceof ApiError ? err.message : "Download failed",
                );
              } finally {
                setExporting(false);
              }
            }}
            className="w-full py-3 rounded-2xl bg-primary text-on-primary font-semibold hover:opacity-90 disabled:opacity-40 transition-all cursor-pointer"
          >
            {exporting ? "Generating…" : "Download CSV"}
          </button>
          {exportError && (
            <p className="text-xs text-error mt-3" data-testid="tx-export-error">
              {exportError}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

function TransactionGroup({
  label,
  transactions,
  currency,
}: {
  label: string;
  transactions: TransactionResponse[];
  currency: string;
}) {
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-4">
        <h3 className="text-sm font-bold text-outline uppercase tracking-widest font-label">
          {label}
        </h3>
        <div className="flex-1 h-[1px] bg-outline-variant/40" />
      </div>
      <div className="grid gap-2">
        {transactions.map((tx) => {
          const isExpense = tx.transaction_type === "expense";
          const sign = isExpense ? "- " : "+ ";
          const amount = `${sign}${formatCurrency(tx.amount, currency)}`;
          const icon = pickIcon(tx.category?.name, tx.transaction_type);
          const detailLeft = tx.category?.name ?? tx.transaction_type;
          const detail = `${detailLeft} • ${formatTime(tx.occurred_at)}`;
          return (
            <div
              key={tx.id}
              className="group flex items-center justify-between p-4 rounded-2xl bg-surface-container-lowest hover:bg-surface-container-low transition-all border border-transparent hover:border-outline-variant/50"
            >
              <div className="flex items-center gap-5">
                <div className="w-12 h-12 rounded-full bg-surface-container-highest flex items-center justify-center text-on-surface-variant">
                  <span
                    className="material-symbols-outlined"
                    style={{ fontVariationSettings: "'FILL' 1" }}
                  >
                    {icon}
                  </span>
                </div>
                <div>
                  <h4 className="text-on-surface font-semibold text-base font-headline">
                    {tx.merchant_name}
                  </h4>
                  <p className="text-xs text-on-surface-variant">{detail}</p>
                </div>
              </div>
              <div className="flex items-center gap-8">
                <span className="px-3 py-1 rounded-lg bg-surface-container-highest text-outline text-[10px] font-bold tracking-wider uppercase">
                  {tx.payment_method}
                </span>
                <div className="text-right w-32">
                  <p
                    className={`text-lg font-bold font-headline tracking-tight ${
                      isExpense ? "text-error" : "text-primary"
                    }`}
                  >
                    {amount}
                  </p>
                  {tx.balance_after != null && (
                    <p className="text-[10px] text-outline">
                      Balance: {formatCurrency(tx.balance_after, currency)}
                    </p>
                  )}
                </div>
                <button className="p-2 opacity-0 group-hover:opacity-100 transition-opacity cursor-pointer">
                  <span className="material-symbols-outlined text-outline hover:text-primary">
                    more_vert
                  </span>
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function FilterField({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <label className="block">
      <span className="text-[10px] uppercase font-bold tracking-widest text-on-surface-variant mb-1.5 block">
        {label}
      </span>
      {children}
    </label>
  );
}
