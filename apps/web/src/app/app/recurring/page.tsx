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
import { useEffect, useRef, useState } from "react";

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
  // The rule the form is changing; null while it is making a new one.
  const [editing, setEditing] = useState<RecurringResponse | null>(null);

  const currency = summary.data?.currency ?? "USD";

  // Edit can be clicked far down the list; the form is at the top.
  const formRef = useRef<HTMLFormElement>(null);
  const editingId = editing?.id;
  useEffect(() => {
    if (!editingId) return;
    formRef.current?.scrollIntoView?.({ block: "start", behavior: "smooth" });
    formRef.current?.querySelector<HTMLInputElement>("input")?.focus({ preventScroll: true });
  }, [editingId]);

  function closeForm() {
    setShowForm(false);
    setEditing(null);
    setSubmitError(null);
    setForm({ ...EMPTY_FORM, start_date: todayIso() });
  }

  function startEdit(rule: RecurringResponse) {
    setEditing(rule);
    setSubmitError(null);
    setForm({
      merchant_name: rule.merchant_name,
      amount: String(rule.amount),
      transaction_type: rule.transaction_type === "income" ? "income" : "expense",
      frequency: rule.frequency as RecurrenceFrequency,
      interval: String(rule.interval),
      category_id: rule.category?.id ?? "",
      description: rule.description ?? "",
      start_date: rule.start_date,
    });
    setShowForm(true);
  }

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
      const details = {
        merchant_name: form.merchant_name.trim(),
        amount: amt,
        transaction_type: form.transaction_type,
        frequency: form.frequency,
        interval,
        category_id: form.category_id || null,
        description: form.description.trim() || null,
      };
      if (editing) {
        // Only what was changed is sent: what was already logged stays
        // as it was, and the change applies from the rule's next date on.
        const before = {
          merchant_name: editing.merchant_name,
          amount: Number(editing.amount),
          transaction_type: editing.transaction_type,
          frequency: editing.frequency,
          interval: editing.interval,
          category_id: editing.category?.id ?? null,
          description: editing.description ?? null,
        };
        const changes = Object.fromEntries(
          Object.entries(details).filter(
            ([field, value]) => value !== before[field as keyof typeof before],
          ),
        );
        if (Object.keys(changes).length > 0) await updateRecurring(editing.id, changes);
      } else {
        await createRecurring({
          ...details,
          payment_method: "card",
          start_date: form.start_date,
        });
      }
      // Reset with a fresh start_date so the picker shows TODAY, not
      // whatever date the previous form had.
      closeForm();
      refresh();
    } catch (err) {
      setSubmitError(
        err instanceof ApiError ? err.message : "Could not save rule.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  // What a button on the page just did, or why it couldn't: these
  // actions used to finish (or fail) without a word.
  const [notice, setNotice] = useState<{ text: string; isError: boolean } | null>(null);
  const [running, setRunning] = useState(false);
  // The rule a button is acting on right now; its buttons wait, so a
  // second click can't send the same change twice.
  const [busyId, setBusyId] = useState<string | null>(null);

  async function act(
    rule: RecurringResponse,
    fn: () => Promise<unknown>,
    failed: string,
    done?: string,
  ) {
    if (busyId) return;
    setBusyId(rule.id);
    setNotice(null);
    try {
      await fn();
      if (done) setNotice({ text: done, isError: false });
      refresh();
    } catch (err) {
      setNotice({ text: err instanceof ApiError ? err.message : failed, isError: true });
    } finally {
      setBusyId(null);
    }
  }

  const togglePause = (rule: RecurringResponse) =>
    act(
      rule,
      () => updateRecurring(rule.id, { is_active: !rule.is_active }),
      "Couldn't change that rule.",
    );

  const remove = (rule: RecurringResponse) =>
    act(
      rule,
      () => deleteRecurring(rule.id),
      "Couldn't delete that rule.",
      `Deleted the rule for ${rule.merchant_name}.`,
    );

  async function runNow() {
    setRunning(true);
    setNotice(null);
    try {
      const { created: added } = await runDueRecurring();
      setNotice({
        text:
          added === 0
            ? "Nothing is due yet. Each rule shows the date it runs next."
            : `Added ${added} transaction${added === 1 ? "" : "s"} that ${added === 1 ? "was" : "were"} due.`,
        isError: false,
      });
      refresh();
    } catch (err) {
      setNotice({
        text: err instanceof ApiError ? err.message : "Couldn't run the rules.",
        isError: true,
      });
    } finally {
      setRunning(false);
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
              disabled={running}
              data-testid="recurring-run-due"
              className="ui-btn ui-btn-secondary"
              title="Add the transactions for any rule due today or earlier"
            >
              {running ? "Running…" : "Run due now"}
            </button>
            <button
              type="button"
              data-testid="recurring-add"
              onClick={() => (showForm ? closeForm() : setShowForm(true))}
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
          ref={formRef}
          onSubmit={onSubmit}
          data-testid="recurring-form"
          className="ui-panel mb-6"
        >
          <div className="ui-panel-header">
            <h2 className="ui-panel-title">
              {editing ? `Edit ${editing.merchant_name}` : "New recurring rule"}
            </h2>
            <button
              type="button"
              onClick={closeForm}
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

            {editing ? (
              // A rule's dates are its history; they aren't edited here.
              <p
                data-testid="recurring-edit-note"
                className="ui-meta col-span-12 self-end text-[12px] sm:col-span-6"
              >
                Next on <span className="ui-num">{editing.next_run_date}</span>. Changes apply
                from then on; what is already logged stays as it is.
              </p>
            ) : (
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
            )}
          </div>

          <div className="flex flex-wrap items-center justify-end gap-3 border-t border-outline-variant px-4 py-3">
            {submitError && (
              <p className="mr-auto text-[13px] text-error">{submitError}</p>
            )}
            <button type="button" onClick={closeForm} className="ui-btn ui-btn-secondary">
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="ui-btn ui-btn-primary"
            >
              {submitting ? "Saving…" : editing ? "Save changes" : "Save rule"}
            </button>
          </div>
        </form>
      )}

      {notice && (
        <p
          role="status"
          data-testid="recurring-notice"
          className={`mb-3 text-[13px] ${notice.isError ? "text-error" : "text-on-surface-variant"}`}
        >
          {notice.text}
        </p>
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
                locked={busyId === r.id || editing?.id === r.id}
                onEdit={() => startEdit(r)}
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
                  locked={busyId === r.id || editing?.id === r.id}
                  onEdit={() => startEdit(r)}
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
  locked,
  onEdit,
  onTogglePause,
  onDelete,
}: {
  rule: RecurringResponse;
  currency: string;
  /** Its buttons wait: an action on it is under way, or it is open in the form. */
  locked: boolean;
  onEdit: () => void;
  onTogglePause: () => void;
  onDelete: () => void;
}) {
  // Deleting asks once more, in the row itself.
  const [confirmDelete, setConfirmDelete] = useState(false);
  return (
    // Wraps: three buttons beside a name and an amount don't fit a phone.
    <li data-testid="recurring-row" className="ui-row flex-wrap">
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
          disabled={locked}
          onClick={onEdit}
          data-testid="recurring-edit"
          className="ui-btn ui-btn-secondary ui-btn-sm"
        >
          Edit
        </button>
        <button
          type="button"
          disabled={locked}
          onClick={onTogglePause}
          className="ui-btn ui-btn-secondary ui-btn-sm"
          title={rule.is_active ? "Pause" : "Resume"}
        >
          {rule.is_active ? "Pause" : "Resume"}
        </button>
        {confirmDelete ? (
          <>
            <button
              type="button"
              disabled={locked}
              onClick={onDelete}
              data-testid="recurring-delete-confirm"
              className="ui-btn ui-btn-danger ui-btn-sm"
            >
              Delete rule
            </button>
            <button
              type="button"
              disabled={locked}
              onClick={() => setConfirmDelete(false)}
              className="ui-btn ui-btn-secondary ui-btn-sm"
            >
              Keep
            </button>
          </>
        ) : (
          <button
            type="button"
            disabled={locked}
            onClick={() => setConfirmDelete(true)}
            data-testid="recurring-delete"
            className="ui-btn ui-btn-danger ui-btn-sm"
          >
            Delete
          </button>
        )}
      </div>
    </li>
  );
}
