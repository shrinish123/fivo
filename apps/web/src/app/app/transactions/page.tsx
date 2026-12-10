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
import { useSearchStore } from "@fivo/store";
import { memo, useEffect, useState } from "react";

import { CallBadge } from "@/components/call-badge";
import { InsightsFeedCard } from "@/components/insights-feed-card";
import { PageHeader } from "@/components/page-header";
import { Tooltip } from "@/components/tooltip";
import { useUser } from "@/components/user-provider";
import { useVoice } from "@/components/voice-provider";
import { useApi } from "@/hooks/use-api";
import { useDebounced } from "@/hooks/use-debounced";
import {
  describeDistribution,
  formatCurrency,
  formatExact,
  formatTime,
  pickIcon,
} from "@/lib/format";
import { dateInZone } from "@/lib/dates";

const ALL_FILTER_ID = "all";
// How long the filters must hold still before the list is fetched.
const FILTER_SETTLE_MS = 300;
const DEFAULT_CATEGORY_LIMIT = 4;

// Toolbar toggle buttons: bordered secondary at rest, a subtle filled +
// darker-border state when selected (the one primary is reserved for the
// page's main action).
const TOGGLE_BASE = "ui-btn ui-btn-secondary";
const TOGGLE_IDLE = "text-on-surface-variant hover:text-on-surface";
const TOGGLE_ACTIVE = "border-outline bg-surface-container-high text-on-surface";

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
  // The search text is the top bar's: one box, one list. The other
  // filters are this page's own.
  const query = useSearchStore((s) => s.query);
  const setQuery = useSearchStore((s) => s.setQuery);
  const [ownFilters, setOwnFilters] = useState<Omit<Filters, "q">>(EMPTY_FILTERS);
  const filters: Filters = { ...ownFilters, q: query };
  const setFilters = ({ q, ...own }: Filters) => {
    setQuery(q);
    setOwnFilters(own);
  };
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
  // ...and only once they have stopped changing: a date typed into the
  // picker changes with every segment, and a search with every letter.
  // Fetching on each one made the list take seconds to settle.
  const filtersKey = useDebounced(JSON.stringify(filters), FILTER_SETTLE_MS);
  const settled = JSON.parse(filtersKey) as Filters;
  const txList = useApi(
    () =>
      listTransactions({
        group_by: "date",
        per_page: 50,
        category_id: categoryParam,
        q: settled.q.trim() || undefined,
        date_from: settled.date_from || undefined,
        date_to: settled.date_to || undefined,
        amount_min: settled.amount_min
          ? Number(settled.amount_min)
          : undefined,
        amount_max: settled.amount_max
          ? Number(settled.amount_max)
          : undefined,
        transaction_type: settled.transaction_type || undefined,
        payment_method: settled.payment_method || undefined,
        status: settled.status || undefined,
        sort_by: settled.sort_by,
        sort_order: settled.sort_order,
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

  const inputCls = "ui-input";
  const filterInput = (patch: Partial<Filters>) =>
    setFilters({ ...filters, ...patch });

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Transactions"
        description="Everything you've spent and earned, grouped by day."
        actions={
          <button
            type="button"
            disabled={exporting}
            data-testid="tx-export-csv"
            title="Download every transaction in the chosen date range as CSV (the search and other filters don't apply)"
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
            className="ui-btn ui-btn-secondary"
          >
            <span className="material-symbols-outlined" aria-hidden>download</span>
            {exporting ? "Generating…" : "Download CSV"}
          </button>
        }
      />

      {exportError && (
        <p
          className="-mt-3 mb-4 text-right text-[13px] text-error"
          data-testid="tx-export-error"
        >
          {exportError}
        </p>
      )}

      {/* Toolbar: category toggles + advanced filter toggle */}
      <section className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <button
            key={ALL_FILTER_ID}
            type="button"
            onClick={() => setActiveFilter(ALL_FILTER_ID)}
            aria-pressed={activeFilter === ALL_FILTER_ID}
            className={`${TOGGLE_BASE} ${
              activeFilter === ALL_FILTER_ID ? TOGGLE_ACTIVE : TOGGLE_IDLE
            }`}
          >
            All
          </button>
          {filterCategories.map((cat) => (
            <button
              key={cat.id}
              type="button"
              onClick={() => setActiveFilter(cat.id)}
              aria-pressed={activeFilter === cat.id}
              className={`${TOGGLE_BASE} ${
                activeFilter === cat.id ? TOGGLE_ACTIVE : TOGGLE_IDLE
              }`}
            >
              {cat.name}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={() => setAdvancedOpen((o) => !o)}
          data-testid="tx-advanced-toggle"
          aria-expanded={advancedOpen}
          className={`${TOGGLE_BASE} ${
            advancedOpen || filterCount > 0 ? TOGGLE_ACTIVE : TOGGLE_IDLE
          }`}
        >
          <span className="material-symbols-outlined" aria-hidden>filter_list</span>
          Filters
          {filterCount > 0 && (
            <span
              data-testid="tx-filter-count"
              className="ui-num inline-flex h-[18px] min-w-[18px] items-center justify-center rounded bg-on-surface px-1 text-[11px] font-semibold text-surface"
            >
              {filterCount}
            </span>
          )}
        </button>
      </section>

      {/* A search that is on is always in view. It is typed in the top
          bar, which a phone doesn't show, or in the Filters panel, which
          may be closed: without this the list would be cut down with
          nothing on screen saying why. */}
      {query.trim() !== "" && (
        <p data-testid="tx-search-chip" className="mb-4 flex items-center gap-2 text-[13px]">
          <span className="ui-chip">
            Search: <span className="font-medium text-on-surface">{query.trim()}</span>
          </span>
          <button
            type="button"
            onClick={() => setQuery("")}
            className="ui-btn ui-btn-ghost ui-btn-sm"
          >
            Clear search
          </button>
        </p>
      )}

      {/* Advanced filter panel */}
      {advancedOpen && (
        <section data-testid="tx-advanced-panel" className="ui-panel mb-6">
          <div className="grid grid-cols-1 gap-4 px-4 py-4 md:grid-cols-2 lg:grid-cols-3">
            <FilterField label="Search">
              <input
                type="text"
                value={filters.q}
                onChange={(e) => filterInput({ q: e.target.value })}
                placeholder="Merchant or description…"
                data-testid="tx-filter-q"
                className={inputCls}
              />
            </FilterField>
            <FilterField label="Type">
              <select
                value={filters.transaction_type}
                onChange={(e) =>
                  filterInput({
                    transaction_type: e.target.value as Filters["transaction_type"],
                  })
                }
                data-testid="tx-filter-type"
                className={inputCls}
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
                  filterInput({
                    payment_method: e.target.value as Filters["payment_method"],
                  })
                }
                data-testid="tx-filter-payment"
                className={inputCls}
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
                onChange={(e) => filterInput({ date_from: e.target.value })}
                data-testid="tx-filter-date-from"
                className={inputCls}
              />
            </FilterField>
            <FilterField label="To">
              <input
                type="date"
                value={filters.date_to}
                onChange={(e) => filterInput({ date_to: e.target.value })}
                data-testid="tx-filter-date-to"
                className={inputCls}
              />
            </FilterField>
            <FilterField label="Status">
              <select
                value={filters.status}
                onChange={(e) =>
                  filterInput({ status: e.target.value as Filters["status"] })
                }
                data-testid="tx-filter-status"
                className={inputCls}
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
                onChange={(e) => filterInput({ amount_min: e.target.value })}
                data-testid="tx-filter-amount-min"
                className={`${inputCls} ui-num`}
              />
            </FilterField>
            <FilterField label="Max amount">
              <input
                type="number"
                inputMode="decimal"
                min="0"
                step="0.01"
                value={filters.amount_max}
                onChange={(e) => filterInput({ amount_max: e.target.value })}
                data-testid="tx-filter-amount-max"
                className={`${inputCls} ui-num`}
              />
            </FilterField>
            <FilterField label="Sort by">
              <div className="flex gap-2">
                <select
                  value={filters.sort_by}
                  onChange={(e) =>
                    filterInput({ sort_by: e.target.value as Filters["sort_by"] })
                  }
                  data-testid="tx-filter-sort-by"
                  className={`${inputCls} flex-1`}
                >
                  <option value="occurred_at">Date</option>
                  <option value="amount">Amount</option>
                  <option value="merchant_name">Merchant</option>
                </select>
                <button
                  type="button"
                  onClick={() =>
                    filterInput({
                      sort_order:
                        filters.sort_order === "asc" ? "desc" : "asc",
                    })
                  }
                  data-testid="tx-filter-sort-order"
                  className="ui-btn ui-btn-secondary w-8 px-0"
                  title={
                    filters.sort_order === "asc" ? "Ascending" : "Descending"
                  }
                >
                  <span className="material-symbols-outlined" aria-hidden>
                    {filters.sort_order === "asc"
                      ? "arrow_upward"
                      : "arrow_downward"}
                  </span>
                </button>
              </div>
            </FilterField>
          </div>

          {filterCount > 0 && (
            <div className="flex justify-end border-t border-outline-variant px-4 py-2">
              <button
                type="button"
                onClick={() => setFilters(EMPTY_FILTERS)}
                data-testid="tx-filter-clear"
                className="ui-btn ui-btn-ghost ui-btn-sm"
              >
                Clear all filters
              </button>
            </div>
          )}
        </section>
      )}

      {/* Transaction list */}
      <div className="flex flex-col gap-6">
        {txList.loading ? (
          <div className="ui-panel">
            <p className="ui-meta px-4 py-6">Loading…</p>
          </div>
        ) : txList.error ? (
          <div className="ui-panel">
            <p className="px-4 py-6 text-[13px] text-error">{txList.error}</p>
          </div>
        ) : isEmpty ? (
          <div className="ui-panel px-4 py-10 text-center">
            <p className="text-[14px] font-medium text-on-surface">
              No transactions yet
            </p>
            <p className="ui-meta mt-1">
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
              onEdit={setEditingTx}
              onDelete={setDeletingTx}
            />
          ))
        )}
      </div>

      {/* Footer — AI insights about this activity. CSV export lives in
          the page header. */}
      <div className="mt-6">
        <InsightsFeedCard refreshKey={refreshTick} limit={2} />
      </div>

      {editingTx && (
        <EditTransactionModal
          tx={editingTx}
          categories={categories.data ?? []}
          timezone={timezone}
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

// Memoised: the page re-renders on every keystroke in the search box
// (the search settles 300 ms later), and re-drawing every row each time was
// about 70 component renders per letter. A day's rows only change when the
// list itself does, so with stable props they skip those renders.
const TransactionGroup = memo(TransactionGroupView);

function TransactionGroupView({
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
    <section>
      <h3 className="ui-label mb-2">{label}</h3>
      <div className="ui-panel">
        <ul className="ui-list">
          {transactions.map((tx) => {
            const isExpense = tx.transaction_type === "expense";
            const sign = isExpense ? "−" : "+";
            const amount = `${sign}${formatCurrency(tx.amount, currency)}`;
            const icon = pickIcon(tx.category?.name, tx.transaction_type);
            const detailLeft = tx.category?.name ?? "Uncategorized";
            const detail = `${detailLeft} · ${formatTime(tx.occurred_at, timezone)}`;
            const exactStamp = formatExact(tx.occurred_at, timezone);
            return (
              <li key={tx.id} className="group ui-row ui-row-hover">
                <span className="material-symbols-outlined shrink-0 text-[18px] text-on-surface-variant" aria-hidden>
                  {icon}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[14px] font-medium text-on-surface">
                    {tx.merchant_name}
                  </p>
                  <div className="ui-meta mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1">
                    <Tooltip label={exactStamp} className="cursor-pointer">
                      {detail}
                    </Tooltip>
                    {tx.recurring_transaction_id && (
                      <span
                        data-testid="tx-recurring-badge"
                        title="Created by a recurring rule"
                        className="ui-chip cursor-pointer"
                      >
                        <span className="material-symbols-outlined" aria-hidden>
                          event_repeat
                        </span>
                        Recurring
                      </span>
                    )}
                    {tx.voice_call_id && (
                      <CallBadge callId={tx.voice_call_id} testId="tx-call-badge" />
                    )}
                    {tx.distribution && (
                      <Tooltip
                        label={describeDistribution(tx.distribution, currency)}
                        className="cursor-pointer"
                      >
                        <span data-testid="tx-distributed-badge" className="ui-chip">
                          <span className="material-symbols-outlined" aria-hidden>
                            splitscreen
                          </span>
                          Distributed
                        </span>
                      </Tooltip>
                    )}
                  </div>
                </div>
                <span className="ui-chip hidden shrink-0 sm:inline-flex">
                  {tx.payment_method}
                </span>
                <p
                  className={`ui-num w-28 shrink-0 text-right text-[14px] font-medium ${
                    isExpense ? "text-on-surface" : "text-primary"
                  }`}
                >
                  {amount}
                </p>
                <div className="relative shrink-0" data-tx-row-menu>
                  <button
                    type="button"
                    data-testid={`tx-menu-${tx.id}`}
                    aria-label="Transaction actions"
                    aria-haspopup="menu"
                    aria-expanded={menuFor === tx.id}
                    onClick={(e) => {
                      e.stopPropagation();
                      setMenuFor(menuFor === tx.id ? null : tx.id);
                    }}
                    className={`ui-btn ui-btn-ghost ui-btn-sm w-7 px-0 transition-opacity ${
                      menuFor === tx.id
                        ? "opacity-100"
                        : "opacity-0 group-hover:opacity-100 focus-visible:opacity-100"
                    }`}
                  >
                    <span className="material-symbols-outlined text-[18px]" aria-hidden>
                      more_horiz
                    </span>
                  </button>
                  {menuFor === tx.id && (
                    <div
                      role="menu"
                      data-testid={`tx-menu-popover-${tx.id}`}
                      className="ui-panel absolute right-0 top-8 z-10 w-36 overflow-hidden py-1"
                    >
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => {
                          setMenuFor(null);
                          onEdit(tx);
                        }}
                        data-testid={`tx-menu-edit-${tx.id}`}
                        className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13.5px] text-on-surface hover:bg-surface-container-high"
                      >
                        <span className="material-symbols-outlined text-[16px] text-on-surface-variant" aria-hidden>
                          edit
                        </span>
                        Update
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => {
                          setMenuFor(null);
                          void onDelete(tx);
                        }}
                        data-testid={`tx-menu-delete-${tx.id}`}
                        className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13.5px] text-error hover:bg-surface-container-high"
                      >
                        <span className="material-symbols-outlined text-[16px]" aria-hidden>
                          delete
                        </span>
                        Delete
                      </button>
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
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
      <span className="ui-label mb-1.5 block">{label}</span>
      {children}
    </label>
  );
}

function EditTransactionModal({
  tx,
  categories,
  timezone,
  onClose,
  onSaved,
}: {
  tx: TransactionResponse;
  categories: CategoryResponse[];
  timezone?: string;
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
  // The month it happened in for the user, which is where it counts.
  const txMonth = dateInZone(tx.occurred_at, timezone).slice(0, 7);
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
      className="fixed inset-0 z-[100] flex items-center justify-center bg-surface-container-lowest/80 p-4"
      onClick={onClose}
    >
      <form
        onSubmit={onSubmit}
        onClick={(e) => e.stopPropagation()}
        className="ui-panel flex max-h-full w-full max-w-xl flex-col overflow-hidden"
      >
        <div className="ui-panel-header">
          <h2 className="ui-panel-title">Edit transaction</h2>
          <button
            type="button"
            onClick={onClose}
            className="ui-btn ui-btn-ghost ui-btn-sm w-7 px-0"
            aria-label="Close"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden>close</span>
          </button>
        </div>

        {/* Each row inside the 12-col grid must declare its own col-span,
            otherwise grid items default to 1 column and the inputs squeeze
            their labels — that's the overlapping-text bug. */}
        <div className="grid grid-cols-12 gap-4 overflow-y-auto px-4 py-4">
          <div className="col-span-12">
            <FilterField label="Merchant">
              <input
                required
                value={form.merchant_name}
                onChange={(e) =>
                  setForm({ ...form, merchant_name: e.target.value })
                }
                data-testid="tx-edit-merchant"
                className="ui-input"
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
                className="ui-input ui-num"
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
                className="ui-input"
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
                className="ui-input"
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
                className="ui-input"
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
                className="ui-input"
              />
            </FilterField>
          </div>

          {/* Distribution section — spreads the txn's budget impact across
              N consecutive months. The actual amount/date/balance impact
              stays untouched; only analytics views (Budget vs Actual,
              spending trend, category breakdown) see the per-month chunks. */}
          <div className="col-span-12 space-y-3 border-t border-outline-variant pt-4">
            <label
              className={`flex items-center justify-between gap-3 ${
                isRecurring ? "cursor-not-allowed opacity-50" : "cursor-pointer"
              }`}
            >
              <div>
                <p className="text-[14px] font-medium text-on-surface">
                  Distribute budget impact
                </p>
                <p className="ui-meta mt-0.5">
                  Spread the budget effect across months. Doesn&apos;t change the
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
                className="h-4 w-4 shrink-0 accent-primary"
              />
            </label>
            {isRecurring && (
              <p className="ui-meta">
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
              const txYear = Number.parseInt(txMonth.slice(0, 4), 10);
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
                        className="ui-input"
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
                        className="ui-input ui-num"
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
                        className="ui-input ui-num"
                      />
                    </FilterField>
                  </div>
                  <p
                    data-testid="tx-edit-dist-preview"
                    className="ui-meta ui-num col-span-12"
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
            <p className="col-span-12 text-[13px] text-error" data-testid="tx-edit-error">
              {error}
            </p>
          )}
        </div>

        <div className="flex justify-end gap-2 border-t border-outline-variant px-4 py-3">
          <button
            type="button"
            onClick={onClose}
            className="ui-btn ui-btn-secondary"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting}
            data-testid="tx-edit-save"
            className="ui-btn ui-btn-primary"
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
      className="fixed inset-0 z-[100] flex items-center justify-center bg-surface-container-lowest/80 p-4"
      onClick={() => {
        if (!submitting) onClose();
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="ui-panel w-full max-w-md overflow-hidden"
      >
        <div className="ui-panel-header">
          <h2 className="ui-panel-title">Delete transaction?</h2>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="ui-btn ui-btn-ghost ui-btn-sm w-7 px-0"
            aria-label="Close"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden>close</span>
          </button>
        </div>

        <div className="px-4 py-4">
          <p className="text-[14px] text-on-surface-variant">
            This removes{" "}
            <span className="font-medium text-on-surface">{tx.merchant_name}</span>{" "}
            (<span className="ui-num">{signed}</span>) and reverses its balance
            impact. This action cannot be undone.
          </p>

          {error && (
            <p data-testid="tx-delete-error" className="mt-3 text-[13px] text-error">
              {error}
            </p>
          )}
        </div>

        <div className="flex justify-end gap-2 border-t border-outline-variant px-4 py-3">
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="ui-btn ui-btn-secondary"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={submitting}
            data-testid="tx-delete-confirm"
            className="ui-btn ui-btn-danger"
          >
            {submitting ? "Deleting…" : "Delete"}
          </button>
        </div>
      </div>
    </div>
  );
}
