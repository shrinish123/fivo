"use client";

import {
  ApiError,
  createRecurring,
  deleteRecurring,
  getAccountsSummary,
  listCategories,
  listRecurring,
  runDueRecurring,
  updateRecurring,
  type RecurrenceFrequency,
  type RecurringResponse,
} from "@fivo/api";
import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { useVoice } from "@/components/voice-provider";
import { useApi } from "@/hooks/use-api";
import { todayInZone } from "@/lib/dates";
import { formatCurrency } from "@/lib/format";

interface FormState {
  merchant_name: string;
  amount: string;
  transaction_type: "expense" | "income";
  frequency: RecurrenceFrequency;
  interval: string;
  category_id: string;
  description: string;
  start_date: string; // YYYY-MM-DD. Defaults to today; future date defers first fire.
}

function todayIso(): string {
  return todayInZone();
}

const EMPTY_FORM: FormState = {
  merchant_name: "",
  amount: "",
  transaction_type: "expense",
  frequency: "monthly",
  interval: "1",
  category_id: "",
  description: "",
  start_date: todayIso(),
};

function frequencyLabel(freq: string, interval: number): string {
  if (interval === 1) {
    return freq.charAt(0).toUpperCase() + freq.slice(1);
  }
  if (freq === "weekly" && interval === 2) return "Biweekly";
  if (freq === "monthly" && interval === 3) return "Quarterly";
  const unit =
    freq === "daily" ? "days"
    : freq === "weekly" ? "weeks"
    : freq === "monthly" ? "months"
    : "years";
  return `Every ${interval} ${unit}`;
}

export default function RecurringPage() {
  const { refreshTick } = useVoice();
  const [bump, setBump] = useState(0);
  const refresh = () => setBump((n) => n + 1);

  const rules = useApi(() => listRecurring(), [bump, refreshTick]);
  const summary = useApi(() => getAccountsSummary(), []);
  const categories = useApi(() => listCategories(), []);

  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);

  const currency = summary.data?.currency ?? "USD";

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitError(null);
    const amt = Number.parseFloat(form.amount);
    if (!Number.isFinite(amt) || amt <= 0) {
      setSubmitError("Amount must be a positive number.");
      return;
    }
    const interval = Math.max(1, Number.parseInt(form.interval, 10) || 1);
    setSubmitting(true);
    try {
      await createRecurring({
        merchant_name: form.merchant_name.trim(),
        amount: amt,
        transaction_type: form.transaction_type,
        payment_method: "card",
        frequency: form.frequency,
        interval,
        category_id: form.category_id || null,
        description: form.description.trim() || null,
        start_date: form.start_date,
      });
      // Reset with a fresh start_date so the picker shows TODAY, not
      // whatever date the previous form had.
      setForm({ ...EMPTY_FORM, start_date: todayIso() });
      setShowForm(false);
      refresh();
    } catch (err) {
      setSubmitError(
        err instanceof ApiError ? err.message : "Could not save rule.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function togglePause(rule: RecurringResponse) {
    try {
      await updateRecurring(rule.id, { is_active: !rule.is_active });
      refresh();
    } catch {
      // surface as inline error below
    }
  }

  async function remove(rule: RecurringResponse) {
    if (!confirm(`Delete the rule for ${rule.merchant_name}?`)) return;
    try {
      await deleteRecurring(rule.id);
      refresh();
    } catch {
      // ignore
    }
  }

  async function runNow() {
    try {
      await runDueRecurring();
      refresh();
    } catch {
      // ignore
    }
  }

  const active = rules.data?.filter((r) => r.is_active) ?? [];
  const paused = rules.data?.filter((r) => !r.is_active) ?? [];

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Recurring"
        description={
          <>
            Rules that auto-create transactions on a schedule. Try the mic too —
            &ldquo;monthly 200 netflix&rdquo; sets one up instantly.
          </>
        }
        actions={
          <>
            <button
              type="button"
              onClick={runNow}
              className="ui-btn ui-btn-secondary"
              title="Materialize any rules whose next occurrence is today or earlier"
            >
              Run due now
            </button>
            <button
              type="button"
              data-testid="recurring-add"
              onClick={() => setShowForm((v) => !v)}
              className={`ui-btn ${showForm ? "ui-btn-secondary" : "ui-btn-primary"}`}
            >
              {showForm ? (
                "Cancel"
              ) : (
                <>
                  <span className="material-symbols-outlined" aria-hidden>add</span>
                  New rule
                </>
              )}
            </button>
          </>
        }
      />

      {showForm && (
        <form
          onSubmit={onSubmit}
          data-testid="recurring-form"
          className="ui-panel mb-6"
        >
          <div className="ui-panel-header">
            <h2 className="ui-panel-title">New recurring rule</h2>
            <button
              type="button"
              onClick={() => setShowForm(false)}
              aria-label="Close"
              className="ui-btn ui-btn-ghost ui-btn-sm"
            >
              <span className="material-symbols-outlined" aria-hidden>close</span>
            </button>
          </div>
          <div className="grid grid-cols-12 gap-4 px-4 py-4">
            <Field label="Merchant" className="col-span-12 sm:col-span-6">
              <input
                required
                value={form.merchant_name}
                onChange={(e) =>
                  setForm({ ...form, merchant_name: e.target.value })
                }
                placeholder="Netflix"
                className="ui-input"
              />
            </Field>
            <Field label="Amount" className="col-span-6 sm:col-span-3">
              <input
                required
                inputMode="decimal"
                value={form.amount}
                onChange={(e) => setForm({ ...form, amount: e.target.value })}
                placeholder="200"
                className="ui-input ui-num"
              />
            </Field>
            <Field label="Type" className="col-span-6 sm:col-span-3">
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
            </Field>

            <Field label="Frequency" className="col-span-8 sm:col-span-4">
              <select
                value={form.frequency}
                onChange={(e) =>
                  setForm({
                    ...form,
                    frequency: e.target.value as RecurrenceFrequency,
                  })
                }
                className="ui-input"
              >
                <option value="daily">Daily</option>
                <option value="weekly">Weekly</option>
                <option value="monthly">Monthly</option>
                <option value="yearly">Yearly</option>
              </select>
            </Field>
            <Field label="Every (interval)" className="col-span-4 sm:col-span-2">
              <input
                type="number"
                min={1}
                max={365}
                value={form.interval}
                onChange={(e) => setForm({ ...form, interval: e.target.value })}
                className="ui-input ui-num"
              />
            </Field>
            <Field label="Category" className="col-span-12 sm:col-span-6">
              <select
                value={form.category_id}
                onChange={(e) =>
                  setForm({ ...form, category_id: e.target.value })
                }
                className="ui-input"
              >
                <option value="">(none)</option>
                {categories.data?.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </Field>

            <Field label="Description (optional)" className="col-span-12 sm:col-span-6">
              <input
                value={form.description}
                onChange={(e) =>
                  setForm({ ...form, description: e.target.value })
                }
                placeholder="Netflix Premium subscription"
                className="ui-input"
              />
            </Field>

            <Field label="Start date" className="col-span-12 sm:col-span-6">
              <input
                type="date"
                value={form.start_date}
                min={todayIso()}
                onChange={(e) =>
                  setForm({ ...form, start_date: e.target.value || todayIso() })
                }
                className="ui-input ui-num"
              />
              <p className="ui-meta mt-1 text-[12px]">
                Today logs the first occurrence now. Pick a future date to skip
                today and start firing later.
              </p>
            </Field>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-3 border-t border-outline-variant px-4 py-3">
            {submitError && (
              <p className="mr-auto text-[13px] text-error">{submitError}</p>
            )}
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="ui-btn ui-btn-secondary"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="ui-btn ui-btn-primary"
            >
              {submitting ? "Saving…" : "Save rule"}
            </button>
          </div>
        </form>
      )}

      <section className="ui-panel">
        <div className="ui-panel-header">
          <h2 className="ui-panel-title">
            Active <span className="ui-num font-normal text-on-surface-variant">({active.length})</span>
          </h2>
        </div>
        {rules.loading ? (
          <p className="ui-meta px-4 py-6">Loading…</p>
        ) : rules.error ? (
          <p className="px-4 py-6 text-[13px] text-error">{rules.error}</p>
        ) : active.length === 0 ? (
          <EmptyState />
        ) : (
          <ul className="ui-list" data-testid="recurring-active-list">
            {active.map((r) => (
              <RuleRow
                key={r.id}
                rule={r}
                currency={currency}
                onTogglePause={() => togglePause(r)}
                onDelete={() => remove(r)}
              />
            ))}
          </ul>
        )}

        {paused.length > 0 && (
          <div className="border-t border-outline-variant">
            <h2 className="ui-label ui-num bg-surface-container-low px-4 py-2">
              Paused ({paused.length})
            </h2>
            <ul className="ui-list border-t border-outline-variant">
              {paused.map((r) => (
                <RuleRow
                  key={r.id}
                  rule={r}
                  currency={currency}
                  onTogglePause={() => togglePause(r)}
                  onDelete={() => remove(r)}
                />
              ))}
            </ul>
          </div>
        )}
      </section>
    </div>
  );
}

function Field({
  label,
  className,
  children,
}: {
  label: string;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <label className={`flex min-w-0 flex-col gap-1.5 ${className ?? ""}`}>
      <span className="ui-label">{label}</span>
      {children}
    </label>
  );
}

function EmptyState() {
  return (
    <div className="px-4 py-10 text-center">
      <p className="text-[14px] font-medium text-on-surface">No recurring rules yet</p>
      <p className="ui-meta mt-1">
        Add one with New rule, or say{" "}
        <span className="font-mono text-on-surface">
          &ldquo;monthly 200 netflix&rdquo;
        </span>{" "}
        on the mic.
      </p>
    </div>
  );
}

function RuleRow({
  rule,
  currency,
  onTogglePause,
  onDelete,
}: {
  rule: RecurringResponse;
  currency: string;
  onTogglePause: () => void;
  onDelete: () => void;
}) {
  return (
    <li data-testid="recurring-row" className="ui-row">
      <span className="material-symbols-outlined text-[18px] text-on-surface-variant" aria-hidden>
        {rule.transaction_type === "income" ? "payments" : "subscriptions"}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <p className="truncate text-[14px] font-medium text-on-surface">
            {rule.merchant_name}
          </p>
          <span className="ui-chip">
            {frequencyLabel(rule.frequency, rule.interval)}
          </span>
        </div>
        <p className="ui-meta mt-0.5 truncate">
          Next on <span className="ui-num">{rule.next_run_date}</span>
          {rule.category ? ` · ${rule.category.name}` : ""}
          {rule.description ? ` · ${rule.description}` : ""}
        </p>
      </div>
      <p
        className={`ui-num text-[14px] font-medium ${
          rule.transaction_type === "income" ? "text-primary" : "text-on-surface"
        }`}
      >
        {rule.transaction_type === "income" ? "+" : ""}
        {formatCurrency(Number(rule.amount), currency)}
      </p>
      <div className="flex shrink-0 items-center gap-1.5">
        <button
          type="button"
          onClick={onTogglePause}
          className="ui-btn ui-btn-secondary ui-btn-sm"
          title={rule.is_active ? "Pause" : "Resume"}
        >
          {rule.is_active ? "Pause" : "Resume"}
        </button>
        <button
          type="button"
          onClick={onDelete}
          className="ui-btn ui-btn-danger ui-btn-sm"
        >
          Delete
        </button>
      </div>
    </li>
  );
}
