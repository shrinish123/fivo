"use client";

import {
  ApiError,
  createLoan,
  deleteLoan,
  listLoans,
  payLoan,
  updateLoan,
  type LoanFrequency,
  type LoanKind,
  type LoanResponse,
} from "@fivo/api";
import { useEffect, useRef, useState } from "react";

import { DueChip, shortDate } from "@/components/next-dues-card";
import { PageHeader } from "@/components/page-header";
import { useUser } from "@/components/user-provider";
import { useVoice } from "@/components/voice-provider";
import { useApi } from "@/hooks/use-api";
import { todayInZone } from "@/lib/dates";
import { formatCurrency } from "@/lib/format";

interface FormState {
  kind: LoanKind;
  name: string;
  lender_name: string;
  amount_due: string;
  min_due: string;
  frequency: LoanFrequency;
  next_due_date: string;
  outstanding: string;
  installments_left: string;
  remind: boolean;
}

function todayIso(): string {
  return todayInZone();
}

const EMPTY_FORM: FormState = {
  kind: "loan",
  name: "",
  lender_name: "",
  amount_due: "",
  min_due: "",
  frequency: "monthly",
  next_due_date: todayIso(),
  outstanding: "",
  installments_left: "",
  remind: false,
};

const FREQUENCY_LABEL: Record<LoanFrequency, string> = {
  weekly: "Weekly",
  fortnightly: "Fortnightly",
  monthly: "Monthly",
};

function optionalNumber(value: string): number | null {
  const n = Number.parseFloat(value);
  return Number.isFinite(n) && n > 0 ? n : null;
}

export default function LoansPage() {
  const { user } = useUser();
  const { refreshTick } = useVoice();
  const [bump, setBump] = useState(0);
  const refresh = () => setBump((n) => n + 1);
  const loans = useApi(() => listLoans(), [bump, refreshTick]);
  const currency = user?.preferred_currency ?? "INR";

  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [rowError, setRowError] = useState<string | null>(null);
  // The loan or card the form is changing; null while it is adding one.
  const [editing, setEditing] = useState<LoanResponse | null>(null);

  const isCard = form.kind === "credit_card";

  function closeForm() {
    setShowForm(false);
    setEditing(null);
    setFormError(null);
    setForm({ ...EMPTY_FORM, next_due_date: todayIso() });
  }

  function startEdit(loan: LoanResponse) {
    setEditing(loan);
    setFormError(null);
    setForm({
      kind: loan.kind,
      name: loan.name,
      lender_name: loan.lender_name ?? "",
      amount_due: String(loan.amount_due),
      min_due: loan.min_due != null ? String(loan.min_due) : "",
      frequency: loan.frequency,
      next_due_date: loan.next_due_date,
      outstanding: loan.outstanding != null ? String(loan.outstanding) : "",
      installments_left: loan.installments_left != null ? String(loan.installments_left) : "",
      remind: loan.remind,
    });
    setShowForm(true);
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    const amount = optionalNumber(form.amount_due);
    if (amount === null) {
      setFormError("Enter the amount due.");
      return;
    }
    setSaving(true);
    try {
      const details = {
        name: form.name.trim(),
        lender_name: form.lender_name.trim() || null,
        amount_due: amount,
        min_due: isCard ? optionalNumber(form.min_due) : null,
        frequency: isCard ? ("monthly" as const) : form.frequency,
        next_due_date: form.next_due_date,
        outstanding: optionalNumber(form.outstanding),
        installments_left: isCard ? null : optionalNumber(form.installments_left),
        remind: form.remind,
      };
      if (editing) {
        // Only what was changed is sent. The row stays live while the
        // form is open elsewhere (a call can mark it paid), and sending
        // back the due date the form opened with would undo that.
        // (A loan stays a loan and a card a card: the kind isn't editable.)
        const before: typeof details = {
          name: editing.name,
          lender_name: editing.lender_name,
          amount_due: editing.amount_due,
          min_due: editing.min_due,
          frequency: editing.frequency,
          next_due_date: editing.next_due_date,
          outstanding: editing.outstanding,
          installments_left: editing.installments_left,
          remind: editing.remind,
        };
        const changes = Object.fromEntries(
          Object.entries(details).filter(
            ([field, value]) => value !== before[field as keyof typeof details],
          ),
        );
        if (Object.keys(changes).length > 0) await updateLoan(editing.id, changes);
      } else {
        await createLoan({ kind: form.kind, ...details });
      }
      closeForm();
      refresh();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Couldn't save it.");
    } finally {
      setSaving(false);
    }
  }

  // The loan a button is acting on right now; its buttons wait, so a
  // second click can't send the same change twice.
  const [busyId, setBusyId] = useState<string | null>(null);

  async function act(loan: LoanResponse, fn: () => Promise<unknown>) {
    if (busyId) return;
    setBusyId(loan.id);
    setRowError(null);
    try {
      await fn();
      refresh();
    } catch (err) {
      setRowError(err instanceof ApiError ? err.message : "Something went wrong.");
    } finally {
      setBusyId(null);
    }
  }

  // Edit can be clicked far down the list; the form is at the top.
  const formRef = useRef<HTMLFormElement>(null);
  const editingId = editing?.id;
  useEffect(() => {
    if (!editingId) return;
    formRef.current?.scrollIntoView?.({ block: "start", behavior: "smooth" });
    formRef.current?.querySelector<HTMLInputElement>("input")?.focus({ preventScroll: true });
  }, [editingId]);

  const active = loans.data?.filter((l) => l.is_active) ?? [];
  const closed = loans.data?.filter((l) => !l.is_active) ?? [];
  const dueNow = active.filter((l) => l.status !== "upcoming");

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Loans & cards"
        description="EMIs and card bills with their due dates. Fivo brings up what's due on your call; say “paid it” to mark it."
        actions={
          <button
            type="button"
            data-testid="loan-add"
            onClick={() => (showForm ? closeForm() : setShowForm(true))}
            className={`ui-btn ${showForm ? "ui-btn-secondary" : "ui-btn-primary"}`}
          >
            {showForm ? (
              "Cancel"
            ) : (
              <>
                <span className="material-symbols-outlined" aria-hidden>add</span>
                Add loan or card
              </>
            )}
          </button>
        }
      />

      {showForm && (
        <form
          ref={formRef}
          onSubmit={onSubmit}
          data-testid="loan-form"
          className="ui-panel mb-6"
        >
          <div className="ui-panel-header">
            <h2 className="ui-panel-title">
              {editing ? `Edit ${editing.name}` : "Add a loan or credit card"}
            </h2>
          </div>
          <div className="grid grid-cols-12 gap-4 px-4 py-4">
            {!editing && (
              <div className="col-span-12 flex gap-2" role="radiogroup" aria-label="Kind">
                {(["loan", "credit_card"] as const).map((k) => (
                  <button
                    key={k}
                    type="button"
                    role="radio"
                    aria-checked={form.kind === k}
                    data-testid={`loan-kind-${k}`}
                    onClick={() => setForm({ ...form, kind: k })}
                    className={`ui-btn ui-btn-sm ${form.kind === k ? "ui-btn-primary" : "ui-btn-secondary"}`}
                  >
                    {k === "loan" ? "Loan / EMI" : "Credit card"}
                  </button>
                ))}
              </div>
            )}
            <Field label="Name" className="col-span-12 sm:col-span-6">
              <input
                required
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder={isCard ? "Shakti Platinum card" : "Bike loan"}
                data-testid="loan-name"
                className="ui-input"
              />
            </Field>
            <Field label={isCard ? "Bank" : "Lender"} className="col-span-12 sm:col-span-6">
              <input
                value={form.lender_name}
                onChange={(e) => setForm({ ...form, lender_name: e.target.value })}
                placeholder={isCard ? "Card issuer" : "Bank or lender"}
                data-testid="loan-lender"
                className="ui-input"
              />
            </Field>
            <Field label={isCard ? "Bill amount" : "EMI amount"} className="col-span-6 sm:col-span-3">
              <input
                required
                inputMode="decimal"
                value={form.amount_due}
                onChange={(e) => setForm({ ...form, amount_due: e.target.value })}
                placeholder={isCard ? "8400" : "1200"}
                data-testid="loan-amount"
                className="ui-input ui-num"
              />
            </Field>
            {isCard ? (
              <Field label="Minimum due" className="col-span-6 sm:col-span-3">
                <input
                  inputMode="decimal"
                  value={form.min_due}
                  onChange={(e) => setForm({ ...form, min_due: e.target.value })}
                  placeholder="420"
                  data-testid="loan-min-due"
                  className="ui-input ui-num"
                />
              </Field>
            ) : (
              <Field label="Repaid" className="col-span-6 sm:col-span-3">
                <select
                  value={form.frequency}
                  onChange={(e) =>
                    setForm({ ...form, frequency: e.target.value as LoanFrequency })
                  }
                  data-testid="loan-frequency"
                  className="ui-input"
                >
                  {(Object.keys(FREQUENCY_LABEL) as LoanFrequency[]).map((f) => (
                    <option key={f} value={f}>
                      {FREQUENCY_LABEL[f]}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            <Field label="Next due date" className="col-span-12 sm:col-span-6">
              <input
                required
                type="date"
                value={form.next_due_date}
                onChange={(e) => setForm({ ...form, next_due_date: e.target.value })}
                data-testid="loan-due-date"
                className="ui-input ui-num"
              />
            </Field>
            <Field label="Still owed (optional)" className="col-span-6 sm:col-span-3">
              <input
                inputMode="decimal"
                value={form.outstanding}
                onChange={(e) => setForm({ ...form, outstanding: e.target.value })}
                placeholder="14400"
                className="ui-input ui-num"
              />
            </Field>
            {!isCard && (
              <Field label="EMIs left (optional)" className="col-span-6 sm:col-span-3">
                <input
                  inputMode="numeric"
                  value={form.installments_left}
                  onChange={(e) => setForm({ ...form, installments_left: e.target.value })}
                  placeholder="12"
                  className="ui-input ui-num"
                />
              </Field>
            )}
            <label className="col-span-12 flex cursor-pointer items-start gap-2.5">
              <input
                type="checkbox"
                checked={form.remind}
                onChange={(e) => setForm({ ...form, remind: e.target.checked })}
                data-testid="loan-remind"
                className="mt-0.5 h-4 w-4 accent-[var(--color-primary)]"
              />
              <span>
                <span className="block text-[14px] text-on-surface">Remind me by call</span>
                <span className="ui-meta block">
                  A short call the day before it&apos;s due, if there&apos;s no daily check-in
                  that day.
                </span>
              </span>
            </label>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-3 border-t border-outline-variant px-4 py-3">
            {formError && <p className="mr-auto text-[13px] text-error">{formError}</p>}
            <button type="button" onClick={closeForm} className="ui-btn ui-btn-secondary">
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              data-testid="loan-save"
              className="ui-btn ui-btn-primary"
            >
              {saving ? "Saving…" : editing ? "Save changes" : "Save"}
            </button>
          </div>
        </form>
      )}

      {dueNow.length > 0 && (
        <p data-testid="loans-due-summary" className="ui-meta mb-3">
          {dueNow.length} due in the next 3 days or overdue ·{" "}
          <span className="ui-num text-on-surface">
            {formatCurrency(
              dueNow.reduce((sum, l) => sum + l.amount_due, 0),
              currency,
            )}
          </span>
        </p>
      )}

      <section className="ui-panel">
        <div className="ui-panel-header">
          <h2 className="ui-panel-title">
            Active <span className="ui-num font-normal text-on-surface-variant">({active.length})</span>
          </h2>
          {rowError && <span className="text-[13px] text-error">{rowError}</span>}
        </div>
        {loans.loading ? (
          <p className="ui-meta px-4 py-6">Loading…</p>
        ) : loans.error ? (
          <p className="px-4 py-6 text-[13px] text-error">{loans.error}</p>
        ) : active.length === 0 ? (
          <div className="px-4 py-10 text-center">
            <p className="text-[14px] font-medium text-on-surface">No loans or cards yet</p>
            <p className="ui-meta mt-1">
              Add your EMIs and card bills so Fivo can remind you before they&apos;re due.
            </p>
          </div>
        ) : (
          <ul className="ui-list" data-testid="loans-active">
            {active.map((loan) => (
              <LoanRow
                key={loan.id}
                loan={loan}
                currency={currency}
                locked={busyId === loan.id || editing?.id === loan.id}
                onEdit={() => startEdit(loan)}
                onPay={(amount) => act(loan, () => payLoan(loan.id, amount ? { amount } : {}))}
                onToggleRemind={() => act(loan, () => updateLoan(loan.id, { remind: !loan.remind }))}
                onDelete={() => act(loan, () => deleteLoan(loan.id))}
              />
            ))}
          </ul>
        )}
        {closed.length > 0 && (
          <div className="border-t border-outline-variant">
            <h2 className="ui-label ui-num bg-surface-container-low px-4 py-2">
              Paid off ({closed.length})
            </h2>
            <ul className="ui-list border-t border-outline-variant">
              {closed.map((loan) => (
                <LoanRow
                  key={loan.id}
                  loan={loan}
                  currency={currency}
                  locked={busyId === loan.id}
                  onDelete={() => act(loan, () => deleteLoan(loan.id))}
                />
              ))}
            </ul>
          </div>
        )}
      </section>
    </div>
  );
}

function LoanRow({
  loan,
  currency,
  locked,
  onEdit,
  onPay,
  onToggleRemind,
  onDelete,
}: {
  loan: LoanResponse;
  currency: string;
  /** Its buttons wait: an action on it is under way, or it is open in the form. */
  locked: boolean;
  onEdit?: () => void;
  onPay?: (amount?: number) => void;
  onToggleRemind?: () => void;
  onDelete: () => void;
}) {
  const [confirmDelete, setConfirmDelete] = useState(false);
  const isCard = loan.kind === "credit_card";
  const details = [
    loan.lender_name,
    isCard ? null : FREQUENCY_LABEL[loan.frequency],
    loan.outstanding != null ? `${formatCurrency(loan.outstanding, currency)} left` : null,
    loan.installments_left != null ? `${loan.installments_left} to go` : null,
    loan.last_payment
      ? `last paid ${shortDate(loan.last_payment.paid_on)}${loan.last_payment.source === "call" ? " on a call" : ""}`
      : null,
  ].filter(Boolean);

  return (
    <li data-testid="loan-row" className="ui-row flex-wrap">
      <span className="material-symbols-outlined text-[18px] text-on-surface-variant" aria-hidden>
        {isCard ? "credit_card" : "account_balance"}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className="truncate text-[14px] font-medium text-on-surface">{loan.name}</p>
          <DueChip loan={loan} />
        </div>
        <p className="ui-meta mt-0.5 truncate">{details.join(" · ")}</p>
        {loan.promise && (
          <p data-testid="loan-promise" className="ui-meta mt-0.5 text-on-surface">
            <span className="material-symbols-outlined mr-1 align-[-3px] text-[15px]" aria-hidden>call</span>
            {promiseLine(loan.promise, currency)}
          </p>
        )}
      </div>
      <div className="text-right">
        <p className="ui-num text-[14px] font-medium text-on-surface">
          {formatCurrency(loan.amount_due, currency)}
        </p>
        {loan.min_due != null && (
          <p className="ui-meta ui-num">min {formatCurrency(loan.min_due, currency)}</p>
        )}
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-1.5">
        {onPay && (
          <>
            <button
              type="button"
              disabled={locked}
              onClick={() => onPay()}
              data-testid="loan-pay"
              className="ui-btn ui-btn-primary ui-btn-sm"
            >
              Mark paid
            </button>
            {loan.min_due != null && (
              <button
                type="button"
                disabled={locked}
                onClick={() => onPay(loan.min_due ?? undefined)}
                data-testid="loan-pay-min"
                className="ui-btn ui-btn-secondary ui-btn-sm"
              >
                Paid minimum
              </button>
            )}
          </>
        )}
        {onEdit && (
          <button
            type="button"
            disabled={locked}
            onClick={onEdit}
            aria-label={`Edit ${loan.name}`}
            data-testid="loan-edit"
            className="ui-btn ui-btn-ghost ui-btn-sm"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden>
              edit
            </span>
          </button>
        )}
        {onToggleRemind && (
          <button
            type="button"
            disabled={locked}
            onClick={onToggleRemind}
            aria-pressed={loan.remind}
            data-testid="loan-remind-toggle"
            title={loan.remind ? "Reminder call on" : "Reminder call off"}
            className="ui-btn ui-btn-ghost ui-btn-sm"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden>
              {loan.remind ? "notifications_active" : "notifications_off"}
            </span>
          </button>
        )}
        {confirmDelete ? (
          <>
            <button
              type="button"
              disabled={locked}
              onClick={onDelete}
              className="ui-btn ui-btn-danger ui-btn-sm"
            >
              Delete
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
            aria-label={`Delete ${loan.name}`}
            className="ui-btn ui-btn-ghost ui-btn-sm"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden>delete</span>
          </button>
        )}
      </div>
    </li>
  );
}

/** What you said on a call: "You said you'll pay by 26 Oct", etc. */
function promiseLine(promise: NonNullable<LoanResponse["promise"]>, currency: string): string {
  if (promise.intent === "will_pay") {
    return promise.pay_by
      ? `You said you'll pay by ${shortDate(promise.pay_by)}`
      : "You said you'll pay on time";
  }
  if (promise.intent === "partial") {
    return `You said you can pay ${formatCurrency(promise.amount ?? 0, currency)} for now`;
  }
  return promise.reason
    ? `You said it's hard this time: ${promise.reason}`
    : "You said it's hard this time";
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
