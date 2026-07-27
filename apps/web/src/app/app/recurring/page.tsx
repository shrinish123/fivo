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

import { useVoice } from "@/components/voice-provider";
import { useApi } from "@/hooks/use-api";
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
  return new Date().toISOString().slice(0, 10);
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
    <div className="max-w-5xl mx-auto space-y-8">
      <header className="flex items-end justify-between">
        <div>
          <p className="text-xs uppercase tracking-widest font-bold text-on-surface-variant mb-1">
            Recurring
          </p>
          <h1 className="text-4xl font-headline font-bold">
            Subscriptions & repeats
          </h1>
          <p className="text-sm text-on-surface-variant mt-2 max-w-xl">
            Rules that auto-create transactions on a schedule. Try the voice
            mic too — &ldquo;monthly 200 netflix&rdquo; sets up a rule
            instantly.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={runNow}
            className="px-4 py-2 rounded-2xl text-sm font-semibold border border-outline-variant/40 text-on-surface hover:bg-surface-container-low transition"
            title="Materialize any rules whose next occurrence is today or earlier"
          >
            Run due now
          </button>
          <button
            type="button"
            data-testid="recurring-add"
            onClick={() => setShowForm((v) => !v)}
            className="px-5 py-2 rounded-2xl bg-primary text-on-primary font-semibold hover:opacity-90 transition"
          >
            {showForm ? "Cancel" : "+ New rule"}
          </button>
        </div>
      </header>

      {showForm && (
        <form
          onSubmit={onSubmit}
          data-testid="recurring-form"
          className="bg-surface-container rounded-3xl p-6 border border-outline-variant/30 grid grid-cols-12 gap-4"
        >
          <Field label="Merchant" className="col-span-6">
            <input
              required
              value={form.merchant_name}
              onChange={(e) =>
                setForm({ ...form, merchant_name: e.target.value })
              }
              placeholder="Netflix"
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface"
            />
          </Field>
          <Field label="Amount" className="col-span-3">
            <input
              required
              inputMode="decimal"
              value={form.amount}
              onChange={(e) => setForm({ ...form, amount: e.target.value })}
              placeholder="200"
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface"
            />
          </Field>
          <Field label="Type" className="col-span-3">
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
          </Field>

          <Field label="Frequency" className="col-span-4">
            <select
              value={form.frequency}
              onChange={(e) =>
                setForm({
                  ...form,
                  frequency: e.target.value as RecurrenceFrequency,
                })
              }
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface"
            >
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
              <option value="yearly">Yearly</option>
            </select>
          </Field>
          <Field label="Every (interval)" className="col-span-2">
            <input
              type="number"
              min={1}
              max={365}
              value={form.interval}
              onChange={(e) => setForm({ ...form, interval: e.target.value })}
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface"
            />
          </Field>
          <Field label="Category" className="col-span-6">
            <select
              value={form.category_id}
              onChange={(e) =>
                setForm({ ...form, category_id: e.target.value })
              }
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface"
            >
              <option value="">(none)</option>
              {categories.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </Field>

          <Field label="Description (optional)" className="col-span-12">
            <input
              value={form.description}
              onChange={(e) =>
                setForm({ ...form, description: e.target.value })
              }
              placeholder="Netflix Premium subscription"
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface"
            />
          </Field>

          <Field label="Start date" className="col-span-12">
            <input
              type="date"
              value={form.start_date}
              min={todayIso()}
              onChange={(e) =>
                setForm({ ...form, start_date: e.target.value || todayIso() })
              }
              className="w-full px-3 py-2 rounded-xl bg-surface border border-outline-variant/40 text-on-surface"
            />
            <p className="mt-1 text-[11px] text-on-surface-variant">
              Today logs the first occurrence now. Pick a future date to skip
              today and start firing later.
            </p>
          </Field>

          {submitError && (
            <p className="col-span-12 text-sm text-error">{submitError}</p>
          )}

          <div className="col-span-12 flex justify-end">
            <button
              type="submit"
              disabled={submitting}
              className="px-6 py-2 rounded-2xl bg-primary text-on-primary font-semibold disabled:opacity-40"
            >
              {submitting ? "Saving…" : "Save rule"}
            </button>
          </div>
        </form>
      )}

      <section>
        <h2 className="text-sm uppercase tracking-widest font-bold text-on-surface-variant mb-3">
          Active ({active.length})
        </h2>
        {rules.loading ? (
          <p className="text-sm text-on-surface-variant">Loading…</p>
        ) : rules.error ? (
          <p className="text-sm text-error">{rules.error}</p>
        ) : active.length === 0 ? (
          <EmptyState />
        ) : (
          <ul className="space-y-3" data-testid="recurring-active-list">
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
      </section>

      {paused.length > 0 && (
        <section>
          <h2 className="text-sm uppercase tracking-widest font-bold text-on-surface-variant mb-3">
            Paused ({paused.length})
          </h2>
          <ul className="space-y-3">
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
        </section>
      )}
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
    <label className={`flex flex-col gap-1 ${className ?? ""}`}>
      <span className="text-[10px] uppercase tracking-widest font-semibold text-on-surface-variant">
        {label}
      </span>
      {children}
    </label>
  );
}

function EmptyState() {
  return (
    <div className="bg-surface-container rounded-3xl p-10 border border-dashed border-outline-variant/40 text-center">
      <p className="text-on-surface-variant text-sm">
        No recurring rules yet. Add one above, or say{" "}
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
    <li
      data-testid="recurring-row"
      className="bg-surface-container rounded-2xl p-5 flex items-center gap-5 border border-outline-variant/30"
    >
      <div className="w-12 h-12 rounded-2xl bg-primary/10 flex items-center justify-center shrink-0">
        <span className="material-symbols-outlined text-primary">
          {rule.transaction_type === "income" ? "payments" : "subscriptions"}
        </span>
      </div>
      <div className="flex-1 min-w-0">
        <div className="flex items-baseline gap-3">
          <p className="font-semibold text-on-surface truncate">
            {rule.merchant_name}
          </p>
          <span className="text-xs uppercase tracking-widest text-on-surface-variant">
            {frequencyLabel(rule.frequency, rule.interval)}
          </span>
        </div>
        <p className="text-xs text-on-surface-variant mt-0.5">
          Next on {rule.next_run_date}
          {rule.category ? ` • ${rule.category.name}` : ""}
          {rule.description ? ` • ${rule.description}` : ""}
        </p>
      </div>
      <p
        className={`font-headline tabular-nums text-xl ${
          rule.transaction_type === "income" ? "text-primary" : "text-on-surface"
        }`}
      >
        {rule.transaction_type === "income" ? "+" : ""}
        {formatCurrency(Number(rule.amount), currency)}
      </p>
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onTogglePause}
          className="text-xs px-3 py-1.5 rounded-xl border border-outline-variant/40 text-on-surface hover:bg-surface-container-low"
          title={rule.is_active ? "Pause" : "Resume"}
        >
          {rule.is_active ? "Pause" : "Resume"}
        </button>
        <button
          type="button"
          onClick={onDelete}
          className="text-xs px-3 py-1.5 rounded-xl border border-outline-variant/40 text-error hover:bg-error/10"
        >
          Delete
        </button>
      </div>
    </li>
  );
}
