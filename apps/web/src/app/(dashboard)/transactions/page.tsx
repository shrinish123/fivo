"use client";

import {
  ApiError,
  clearTransactionDistribution,
  deleteTransaction,
  downloadTransactionsCsv,
  getAccountsSummary,
  listCategories,
  listTransactions,
  setTransactionDistribution,
  updateTransaction,
  type CategoryResponse,
  type TransactionUpdate,
  type TransactionResponse,
} from "@fivo/api";
import { useEffect, useRef, useState } from "react";

import { InsightsFeedCard } from "@/components/insights-feed-card";
import { Tooltip } from "@/components/tooltip";
import { useUser } from "@/components/user-provider";
import { useVoice } from "@/components/voice-provider";
import { useApi } from "@/hooks/use-api";
import {
  describeDistribution,
  formatCurrency,
  formatExact,
  formatTime,
  pickIcon,
} from "@/lib/format";

const ALL_FILTER_ID = "all";
const DEFAULT_CATEGORY_LIMIT = 4;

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
  // Per-row menu + edit/delete modals
  const [menuFor, setMenuFor] = useState<string | null>(null);
  const [editingTx, setEditingTx] = useState<TransactionResponse | null>(null);
  const [deletingTx, setDeletingTx] = useState<TransactionResponse | null>(null);
  const [localBump, setLocalBump] = useState(0);
  const refreshList = () => setLocalBump((n) => n + 1);

  // Close any open per-row menu when clicking outside it. The menu sits
  // inside the row, but the row itself has `cursor-pointer` so clicks
  // anywhere would re-open it without this; capture-phase guarantees we
  // run before the row's own click handlers.
  useEffect(() => {
    if (menuFor == null) return;
    const close = (e: MouseEvent) => {
      const tgt = e.target as HTMLElement | null;
      if (tgt?.closest("[data-tx-row-menu]")) return;
      setMenuFor(null);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [menuFor]);

  const { refreshTick } = useVoice();
  const { user } = useUser();
  const timezone = user?.timezone || undefined;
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
    [categoryParam, filtersKey, refreshTick, localBump],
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
              timezone={timezone}
              menuFor={menuFor}
              setMenuFor={setMenuFor}
              onEdit={(tx) => setEditingTx(tx)}
              onDelete={(tx) => setDeletingTx(tx)}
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

      {editingTx && (
        <EditTransactionModal
          tx={editingTx}
          categories={categories.data ?? []}
          onClose={() => setEditingTx(null)}
          onSaved={() => {
            setEditingTx(null);
            refreshList();
          }}
        />
      )}

      {deletingTx && (
        <DeleteTransactionModal
          tx={deletingTx}
          currency={currency}
          onClose={() => setDeletingTx(null)}
          onDeleted={() => {
            setDeletingTx(null);
            refreshList();
          }}
        />
      )}
    </div>
  );
}

function TransactionGroup({
  label,
  transactions,
  currency,
  timezone,
  menuFor,
  setMenuFor,
  onEdit,
  onDelete,
}: {
  label: string;
  transactions: TransactionResponse[];
  currency: string;
  timezone?: string;
  menuFor: string | null;
  setMenuFor: (id: string | null) => void;
  onEdit: (tx: TransactionResponse) => void;
  onDelete: (tx: TransactionResponse) => void | Promise<void>;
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
          const detail = `${detailLeft} • ${formatTime(tx.occurred_at, timezone)}`;
          const exactStamp = formatExact(tx.occurred_at, timezone);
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
                  <p className="text-xs text-on-surface-variant flex items-center gap-3 mt-0.5">
                    <Tooltip label={exactStamp} className="cursor-pointer">
                      {detail}
                    </Tooltip>
                    {tx.recurring_transaction_id && (
                      <span
                        data-testid="tx-recurring-badge"
                        title="Created by a recurring rule"
                        className="inline-flex items-center gap-1 text-primary font-semibold tracking-wide cursor-pointer"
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
                        label={describeDistribution(tx.distribution, currency)}
                        className="cursor-pointer"
                      >
                        <span
                          data-testid="tx-distributed-badge"
                          className="inline-flex items-center gap-1 text-primary font-semibold tracking-wide"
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
                <div className="relative" data-tx-row-menu>
                  <button
                    type="button"
                    data-testid={`tx-menu-${tx.id}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      setMenuFor(menuFor === tx.id ? null : tx.id);
                    }}
                    className={`p-2 transition-opacity cursor-pointer ${
                      menuFor === tx.id
                        ? "opacity-100"
                        : "opacity-0 group-hover:opacity-100"
                    }`}
                  >
                    <span className="material-symbols-outlined text-outline hover:text-primary">
                      more_vert
                    </span>
                  </button>
                  {menuFor === tx.id && (
                    <div
                      role="menu"
                      data-testid={`tx-menu-popover-${tx.id}`}
                      className="absolute right-0 top-10 z-10 w-36 rounded-xl bg-surface-container-high border border-outline-variant/40 shadow-lg overflow-hidden"
                    >
                      <button
                        type="button"
                        onClick={() => {
                          setMenuFor(null);
                          onEdit(tx);
                        }}
                        data-testid={`tx-menu-edit-${tx.id}`}
                        className="w-full text-left px-3 py-2 text-sm text-on-surface hover:bg-surface-container-highest flex items-center gap-2"
                      >
                        <span className="material-symbols-outlined text-[16px]">
                          edit
                        </span>
                        Update
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setMenuFor(null);
                          void onDelete(tx);
                        }}
                        data-testid={`tx-menu-delete-${tx.id}`}
                        className="w-full text-left px-3 py-2 text-sm text-error hover:bg-error/10 flex items-center gap-2"
                      >
                        <span className="material-symbols-outlined text-[16px]">
                          delete
                        </span>
                        Delete
                      </button>
                    </div>
                  )}
                </div>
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

function EditTransactionModal({
  tx,
  categories,
  onClose,
  onSaved,
}: {
  tx: TransactionResponse;
  categories: CategoryResponse[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [form, setForm] = useState({
    merchant_name: tx.merchant_name,
    amount: String(tx.amount),
    transaction_type: tx.transaction_type as "expense" | "income",
    category_id: tx.category?.id ?? "",
    payment_method: tx.payment_method as
      | "upi"
      | "card"
      | "bank_transfer"
      | "cash"
      | "wallet",
    description: tx.description ?? "",
  });

  // Distribution state — independent of the txn PATCH because it has its
  // own endpoint. `enabled` toggles the section; on submit we diff against
  // the original tx.distribution to decide PUT vs DELETE vs no-op.
  const isRecurring = tx.recurring_transaction_id != null;
  const txMonth =
    tx.occurred_at.slice(0, 7) || new Date().toISOString().slice(0, 7);
  const [dist, setDist] = useState({
    enabled: tx.distribution != null,
    startMonth:
      tx.distribution?.start_month?.slice(0, 7) ?? txMonth,
    months: String(tx.distribution?.months ?? 3),
  });

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [onClose]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const amt = Number.parseFloat(form.amount);
    if (!Number.isFinite(amt) || amt <= 0) {
      setError("Amount must be a positive number.");
      return;
    }

    // Build a diff-only patch — sending fields that didn't change is harmless
    // but a smaller payload also makes the request log cleaner.
    const patch: TransactionUpdate = {};
    if (form.merchant_name.trim() !== tx.merchant_name) {
      patch.merchant_name = form.merchant_name.trim();
    }
    if (amt !== Number(tx.amount)) patch.amount = amt;
    if (form.transaction_type !== tx.transaction_type) {
      patch.transaction_type = form.transaction_type;
    }
    if ((form.category_id || null) !== (tx.category?.id ?? null)) {
      patch.category_id = form.category_id || null;
    }
    if (form.payment_method !== tx.payment_method) {
      patch.payment_method = form.payment_method;
    }
    if (form.description !== (tx.description ?? "")) {
      patch.description = form.description || null;
    }

    // Decide what (if anything) needs to happen on the distribution side.
    const had = tx.distribution != null;
    const wants = dist.enabled && !isRecurring;
    const monthsN = Math.max(
      1,
      Math.min(120, Number.parseInt(dist.months, 10) || 1),
    );
    const startMonthIso = `${dist.startMonth}-01`;
    const changed =
      had !== wants ||
      (wants &&
        (tx.distribution?.start_month !== startMonthIso ||
          tx.distribution?.months !== monthsN));

    if (Object.keys(patch).length === 0 && !changed) {
      onClose();
      return;
    }

    setSubmitting(true);
    try {
      // Patch the txn first — that way if user also bumped the amount the
      // subsequent distribution PUT is computed against the new amount on
      // the server side.
      if (Object.keys(patch).length > 0) {
        await updateTransaction(tx.id, patch);
      }
      if (changed) {
        if (wants) {
          await setTransactionDistribution(tx.id, {
            start_month: startMonthIso,
            months: monthsN,
          });
        } else if (had) {
          await clearTransactionDistribution(tx.id);
        }
      }
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save changes");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      data-testid="tx-edit-modal"
      className="fixed inset-0 z-[100] flex items-center justify-center p-6 bg-surface-container-lowest/80 backdrop-blur-md"
      onClick={onClose}
    >
      <form
        onSubmit={onSubmit}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-xl bg-surface-container rounded-3xl p-6 border border-outline-variant/40 grid grid-cols-12 gap-4"
      >
        <div className="col-span-12 flex items-center justify-between">
          <h3 className="text-xl font-headline font-bold">Edit transaction</h3>
          <button
            type="button"
            onClick={onClose}
            className="text-on-surface-variant hover:text-on-surface"
            aria-label="Close"
          >
            <span className="material-symbols-outlined">close</span>
          </button>
        </div>

        {/* Each row inside the 12-col grid must declare its own col-span,
            otherwise grid items default to 1 column and the inputs squeeze
            their labels — that's the overlapping-text bug. */}
        <div className="col-span-12">
          <FilterField label="Merchant">
            <input
              required
              value={form.merchant_name}
              onChange={(e) =>
                setForm({ ...form, merchant_name: e.target.value })
              }
              data-testid="tx-edit-merchant"
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface"
            />
          </FilterField>
        </div>

        <div className="col-span-6">
          <FilterField label="Amount">
            <input
              required
              inputMode="decimal"
              value={form.amount}
              onChange={(e) => setForm({ ...form, amount: e.target.value })}
              data-testid="tx-edit-amount"
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface tabular-nums"
            />
          </FilterField>
        </div>
        <div className="col-span-6">
          <FilterField label="Type">
            <select
              value={form.transaction_type}
              onChange={(e) =>
                setForm({
                  ...form,
                  transaction_type: e.target.value as "expense" | "income",
                })
              }
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface"
            >
              <option value="expense">Expense</option>
              <option value="income">Income</option>
            </select>
          </FilterField>
        </div>

        <div className="col-span-6">
          <FilterField label="Category">
            <select
              value={form.category_id}
              onChange={(e) =>
                setForm({ ...form, category_id: e.target.value })
              }
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface"
            >
              <option value="">(none)</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </FilterField>
        </div>
        <div className="col-span-6">
          <FilterField label="Payment method">
            <select
              value={form.payment_method}
              onChange={(e) =>
                setForm({
                  ...form,
                  payment_method: e.target.value as typeof form.payment_method,
                })
              }
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface"
            >
              <option value="card">Card</option>
              <option value="upi">UPI</option>
              <option value="bank_transfer">Bank transfer</option>
              <option value="cash">Cash</option>
              <option value="wallet">Wallet</option>
            </select>
          </FilterField>
        </div>

        <div className="col-span-12">
          <FilterField label="Description">
            <input
              value={form.description}
              onChange={(e) =>
                setForm({ ...form, description: e.target.value })
              }
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface"
            />
          </FilterField>
        </div>

        {/* Distribution section — spreads the txn's budget impact across
            N consecutive months. The actual amount/date/balance impact
            stays untouched; only analytics views (Budget vs Actual,
            spending trend, category breakdown) see the per-month chunks. */}
        <div className="col-span-12 border-t border-outline-variant/30 pt-4 mt-2 space-y-3">
          <label
            className={`flex items-center justify-between gap-3 ${
              isRecurring ? "cursor-not-allowed opacity-50" : "cursor-pointer"
            }`}
          >
            <div>
              <p className="text-xs font-bold uppercase tracking-widest text-on-surface">
                Distribute budget impact
              </p>
              <p className="text-[11px] text-on-surface-variant">
                Spread the budget effect across months. Doesn't change the
                amount, date, or balance.
              </p>
            </div>
            <input
              type="checkbox"
              data-testid="tx-edit-distribute-toggle"
              disabled={isRecurring}
              checked={dist.enabled}
              onChange={(e) =>
                setDist({ ...dist, enabled: e.target.checked })
              }
              className="w-5 h-5 accent-primary"
            />
          </label>
          {isRecurring && (
            <p className="text-[11px] text-on-surface-variant italic">
              This transaction came from a recurring rule and is already
              distributed cycle by cycle.
            </p>
          )}
          {dist.enabled && !isRecurring && (() => {
            // Pull the year and month components out of the stored
            // "YYYY-MM" string so each select can drive its own piece.
            const [startYearStr, startMonthStr] = dist.startMonth.split("-");
            const startYear = Number.parseInt(startYearStr, 10);
            const startMonthNum = Number.parseInt(startMonthStr, 10);
            const txYear = Number.parseInt(tx.occurred_at.slice(0, 4), 10);
            const thisYear = new Date().getFullYear();
            const yearMin = Math.min(txYear, thisYear) - 2;
            const yearMax = Math.max(txYear, thisYear) + 5;
            const yearOpts: number[] = [];
            for (let y = yearMin; y <= yearMax; y++) yearOpts.push(y);

            const setYM = (y: number, m: number) => {
              const mm = String(m).padStart(2, "0");
              setDist({ ...dist, startMonth: `${y}-${mm}` });
            };

            const monthsN = Math.max(
              1,
              Math.min(120, Number.parseInt(dist.months, 10) || 1),
            );
            const amt =
              Number.parseFloat(form.amount) || Number(tx.amount) || 0;
            const perMonth = amt / monthsN;

            const MONTH_NAMES = [
              "January", "February", "March", "April", "May", "June",
              "July", "August", "September", "October", "November", "December",
            ];

            return (
              <div className="grid grid-cols-12 gap-4">
                <div className="col-span-5">
                  <FilterField label="Start month">
                    <select
                      value={startMonthNum}
                      onChange={(e) =>
                        setYM(startYear, Number.parseInt(e.target.value, 10))
                      }
                      data-testid="tx-edit-dist-start-month"
                      className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface"
                    >
                      {MONTH_NAMES.map((name, i) => (
                        <option key={i} value={i + 1}>
                          {name}
                        </option>
                      ))}
                    </select>
                  </FilterField>
                </div>
                <div className="col-span-3">
                  <FilterField label="Year">
                    <select
                      value={startYear}
                      onChange={(e) =>
                        setYM(Number.parseInt(e.target.value, 10), startMonthNum)
                      }
                      data-testid="tx-edit-dist-start-year"
                      className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface tabular-nums"
                    >
                      {yearOpts.map((y) => (
                        <option key={y} value={y}>
                          {y}
                        </option>
                      ))}
                    </select>
                  </FilterField>
                </div>
                <div className="col-span-4">
                  <FilterField label="Months">
                    <input
                      type="number"
                      min={1}
                      max={120}
                      value={dist.months}
                      onChange={(e) =>
                        setDist({ ...dist, months: e.target.value })
                      }
                      data-testid="tx-edit-dist-months"
                      className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface tabular-nums"
                    />
                  </FilterField>
                </div>
                <p
                  data-testid="tx-edit-dist-preview"
                  className="col-span-12 text-[11px] text-on-surface-variant"
                >
                  Preview: ~
                  {perMonth.toLocaleString(undefined, {
                    maximumFractionDigits: 2,
                  })}{" "}
                  / month across {monthsN}{" "}
                  {monthsN === 1 ? "month" : "months"}
                  {" — "}rounding goes to the last bucket.
                </p>
              </div>
            );
          })()}
        </div>

        {error && (
          <p className="col-span-12 text-sm text-error" data-testid="tx-edit-error">
            {error}
          </p>
        )}

        <div className="col-span-12 flex justify-end gap-2 mt-2">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-2xl text-sm border border-outline-variant/40 text-on-surface hover:bg-surface-container-low"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting}
            data-testid="tx-edit-save"
            className="px-6 py-2 rounded-2xl bg-primary text-on-primary font-semibold disabled:opacity-40"
          >
            {submitting ? "Saving…" : "Save"}
          </button>
        </div>
      </form>
    </div>
  );
}

function DeleteTransactionModal({
  tx,
  currency,
  onClose,
  onDeleted,
}: {
  tx: TransactionResponse;
  currency: string;
  onClose: () => void;
  onDeleted: () => void;
}) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !submitting) onClose();
    };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [onClose, submitting]);

  async function onConfirm() {
    setError(null);
    setSubmitting(true);
    try {
      await deleteTransaction(tx.id);
      onDeleted();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't delete");
      setSubmitting(false);
    }
  }

  const isExpense = tx.transaction_type === "expense";
  const signed = `${isExpense ? "-" : "+"}${formatCurrency(tx.amount, currency)}`;

  return (
    <div
      data-testid="tx-delete-modal"
      className="fixed inset-0 z-[100] flex items-center justify-center p-6 bg-surface-container-lowest/80 backdrop-blur-md"
      onClick={() => {
        if (!submitting) onClose();
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md bg-surface-container rounded-3xl p-6 border border-outline-variant/40"
      >
        <div className="flex items-start gap-4">
          <div className="w-12 h-12 rounded-2xl bg-error/10 flex items-center justify-center shrink-0">
            <span className="material-symbols-outlined text-error">
              warning
            </span>
          </div>
          <div className="flex-1 min-w-0">
            <h3 className="text-lg font-headline font-bold">
              Delete transaction?
            </h3>
            <p className="text-sm text-on-surface-variant mt-1">
              This removes <span className="font-semibold">{tx.merchant_name}</span>{" "}
              ({signed}) and reverses its balance impact. This action cannot
              be undone.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="text-on-surface-variant hover:text-on-surface"
            aria-label="Close"
          >
            <span className="material-symbols-outlined">close</span>
          </button>
        </div>

        {error && (
          <p
            data-testid="tx-delete-error"
            className="text-sm text-error mt-4 pl-16"
          >
            {error}
          </p>
        )}

        <div className="flex justify-end gap-2 mt-6">
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="px-4 py-2 rounded-2xl text-sm border border-outline-variant/40 text-on-surface hover:bg-surface-container-low disabled:opacity-40"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={submitting}
            data-testid="tx-delete-confirm"
            className="px-6 py-2 rounded-2xl bg-error text-on-error font-semibold disabled:opacity-40"
          >
            {submitting ? "Deleting…" : "Delete"}
          </button>
        </div>
      </div>
    </div>
  );
}
