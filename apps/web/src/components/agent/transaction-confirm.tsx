"use client";

import { useState } from "react";

import type { ProposalCard } from "@fivo/store";
import { useAgentStore } from "@fivo/store";

import { useUser } from "@/components/user-provider";
import { dateInZone, middayInZone } from "@/lib/dates";
import { formatCurrency } from "@/lib/format";

/**
 * Confirmation card for kind="transaction" proposals.
 *
 * Three shapes behind one kind, keyed on payload.op:
 *   create — mirrors the voice review modal (merchant, amount, type,
 *            date, payment method, description), all editable.
 *   update — same form minus the date, plus a "was X" hint on every
 *            field the agent changed.
 *   delete — no form at all. A delete has no field worth editing, only
 *            details the user needs to recognise the row, so it renders
 *            read-only with a destructive confirm.
 */
const INPUT_CLASS = "ui-input ui-num disabled:cursor-not-allowed disabled:opacity-60";

export function TransactionConfirm({ proposal }: { proposal: ProposalCard }) {
  const payload = proposal.payload as { op?: string };
  if (payload.op === "delete") {
    return <TransactionDeleteConfirm proposal={proposal} />;
  }
  return <TransactionFormConfirm proposal={proposal} />;
}

function TransactionFormConfirm({ proposal }: { proposal: ProposalCard }) {
  const confirmProposal = useAgentStore((s) => s.confirmProposal);
  const cancelProposal = useAgentStore((s) => s.cancelProposal);

  const payload = proposal.payload as {
    op?: string;
    merchant_name?: string;
    amount?: string;
    transaction_type?: "expense" | "income";
    category_name?: string | null;
    account_name?: string;
    occurred_at?: string;
    description?: string | null;
    payment_method?: string;
    changed_fields?: string[];
    previous?: Record<string, unknown>;
    // A new purchase drafted already spread over months: saved with it.
    // `follows_date`: no month was named, so the spread starts in the month
    // of the purchase's date, as the date field stands.
    distribution?: { months: number; start_month: string; follows_date?: boolean };
  };

  const isEdit = payload.op === "update";
  const previous = payload.previous ?? {};
  const changed = new Set(payload.changed_fields ?? []);
  // "was ₹500" under a field the agent rewrote — the user should never
  // have to diff the card against their memory of the original row.
  const wasHint = (field: string, key: string): string | null => {
    if (!isEdit || !changed.has(field)) return null;
    const prior = previous[key];
    return prior === null || prior === undefined ? null : `was ${String(prior)}`;
  };

  const [merchant, setMerchant] = useState(payload.merchant_name ?? "");
  const [amount, setAmount] = useState(payload.amount ?? "");
  const [txType, setTxType] = useState<"expense" | "income">(
    payload.transaction_type ?? "expense",
  );
  // The draft's moment as a date on the user's own calendar: at 1 am in
  // India it is still yesterday in UTC.
  const { user } = useUser();
  const timeZone = user?.timezone || undefined;
  const draftedDate = payload.occurred_at ? dateInZone(payload.occurred_at, timeZone) : "";
  const [occurredDate, setOccurredDate] = useState(draftedDate);
  const [description, setDescription] = useState(payload.description ?? "");
  const [payment, setPayment] = useState(payload.payment_method ?? "card");

  const disabled =
    proposal.status === "committing" ||
    proposal.status === "committed" ||
    proposal.status === "cancelling" ||
    proposal.status === "cancelled";

  // The spread that saving this draft sets up, in words, as the card
  // stands: the per-month figure follows the amount, the months follow the
  // date when no month was named, and an income isn't spread at all. The
  // server works the saved spread out the same way (the last month takes
  // any rounding).
  const spread = txType === "expense" ? payload.distribution : undefined;
  const spreadFrom = spread?.follows_date && occurredDate ? occurredDate : spread?.start_month;
  const spreadLine = spread && spreadFrom
    ? `Counted over ${spread.months} months, ${monthRange(spreadFrom, spread.months)}: ${
        Number(amount) > 0
          ? `${formatCurrency(Number(amount) / spread.months, user?.preferred_currency ?? "INR")} a month`
          : "an equal share each month"
      }`
    : null;

  if (proposal.status === "committed") {
    return (
      <div className="ui-panel flex items-center gap-2 px-4 py-3 text-on-surface">
        <span
          className="material-symbols-outlined text-[18px] text-on-surface-variant"
          aria-hidden
        >
          check_circle
        </span>
        <p className="text-[13.5px]">
          {isEdit ? "Updated" : "Saved"}: <strong>{merchant}</strong> ·{" "}
          {Number(amount).toLocaleString()} ({txType})
          {spread ? ` · spread over ${spread.months} months` : ""}
        </p>
      </div>
    );
  }

  if (proposal.status === "cancelled") {
    return (
      <div className="ui-panel flex items-center gap-2 px-4 py-3 text-on-surface-variant">
        <span
          className="material-symbols-outlined text-[18px] text-on-surface-variant"
          aria-hidden
        >
          do_disturb
        </span>
        <p className="text-[13.5px]">
          {isEdit ? "Edit discarded." : "Transaction cancelled."}
        </p>
      </div>
    );
  }

  const onSave = () => {
    const edits: Record<string, unknown> = {
      merchant_name: merchant.trim(),
      amount: amount.trim(),
      transaction_type: txType,
      description: description.trim() || null,
      payment_method: payment,
    };
    // An update payload has no occurred_at — the transaction keeps the
    // date it already has. Only creates carry one.
    if (!isEdit) {
      // Left as drafted, it keeps the draft's own moment. A date the user
      // picked is saved as midday on that day where they are, so it stays
      // on that day in every report.
      edits.occurred_at =
        occurredDate && occurredDate !== draftedDate
          ? middayInZone(occurredDate, timeZone)
          : payload.occurred_at;
    }
    void confirmProposal(proposal.proposalId, edits);
  };

  return (
    <div className="ui-panel overflow-hidden">
      <div className="ui-panel-header">
        <div className="flex min-w-0 items-center gap-2">
          <span
            className="material-symbols-outlined text-[18px] text-on-surface-variant"
            aria-hidden
          >
            receipt_long
          </span>
          <h3 className="ui-panel-title truncate">
            {isEdit
              ? "Edit transaction"
              : txType === "income"
                ? "Income"
                : "Transaction"}
          </h3>
        </div>
        <span className="ui-chip shrink-0">Review &amp; save</span>
      </div>

      <div className="grid grid-cols-2 gap-3 px-4 py-4">
        <Field
          label="Merchant"
          className="col-span-2"
          hint={wasHint("merchant", "merchant_name")}
        >
          <input
            type="text"
            value={merchant}
            onChange={(e) => setMerchant(e.target.value)}
            disabled={disabled}
            className={INPUT_CLASS}
          />
        </Field>
        <Field label="Amount" hint={wasHint("amount", "amount")}>
          <input
            type="text"
            inputMode="decimal"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            disabled={disabled}
            className={INPUT_CLASS}
          />
        </Field>
        <Field
          label="Type"
          hint={wasHint("transaction_type", "transaction_type")}
        >
          <select
            value={txType}
            onChange={(e) => setTxType(e.target.value as "expense" | "income")}
            disabled={disabled}
            className={INPUT_CLASS}
          >
            <option value="expense">Expense</option>
            <option value="income">Income</option>
          </select>
        </Field>
        {isEdit ? null : (
          <Field label="Date">
            <input
              type="date"
              value={occurredDate}
              onChange={(e) => setOccurredDate(e.target.value)}
              disabled={disabled}
              className={INPUT_CLASS}
            />
          </Field>
        )}
        <Field label="Payment" hint={wasHint("payment_method", "payment_method")}>
          <select
            value={payment}
            onChange={(e) => setPayment(e.target.value)}
            disabled={disabled}
            className={INPUT_CLASS}
          >
            <option value="card">Card</option>
            <option value="upi">UPI</option>
            <option value="cash">Cash</option>
            <option value="bank_transfer">Bank transfer</option>
            <option value="wallet">Wallet</option>
          </select>
        </Field>
        <Field
          label="Description"
          className="col-span-2"
          hint={wasHint("description", "description")}
        >
          <input
            type="text"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Optional"
            disabled={disabled}
            className={INPUT_CLASS}
          />
        </Field>
      </div>

      {spreadLine && (
        <p
          data-testid="txn-spread"
          className="ui-num border-t border-outline-variant px-4 py-3 text-[13px] text-on-surface"
        >
          {spreadLine}
        </p>
      )}

      <footer className="flex items-center justify-between gap-3 border-t border-outline-variant px-4 py-3">
        <p className="ui-meta ui-num truncate">
          {payload.category_name ? `${payload.category_name} · ` : ""}
          {payload.account_name ?? "Account"}
        </p>
        <div className="flex shrink-0 gap-2">
          <button
            type="button"
            onClick={() => cancelProposal(proposal.proposalId)}
            disabled={disabled}
            className="ui-btn ui-btn-secondary ui-btn-sm"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onSave}
            disabled={disabled}
            className="ui-btn ui-btn-primary ui-btn-sm"
          >
            {proposal.status === "committing"
              ? "Saving…"
              : isEdit
                ? "Save changes"
                : "Save"}
          </button>
        </div>
      </footer>

      {proposal.error ? (
        <p className="border-t border-outline-variant px-4 py-2 text-[13px] text-error">
          {proposal.error}
        </p>
      ) : null}
    </div>
  );
}

/**
 * op="delete" — read-only, destructive. Deliberately not a form: there is
 * nothing to edit about a deletion, and rendering editable fields next to
 * a Delete button invites the user to think they're saving an edit.
 */
function TransactionDeleteConfirm({ proposal }: { proposal: ProposalCard }) {
  const confirmProposal = useAgentStore((s) => s.confirmProposal);
  const cancelProposal = useAgentStore((s) => s.cancelProposal);

  const payload = proposal.payload as {
    merchant_name?: string;
    amount?: string;
    transaction_type?: string;
    occurred_at?: string;
  };

  const disabled =
    proposal.status === "committing" ||
    proposal.status === "committed" ||
    proposal.status === "cancelling" ||
    proposal.status === "cancelled";

  if (proposal.status === "committed") {
    return (
      <div className="ui-panel flex items-center gap-2 px-4 py-3 text-on-surface-variant">
        <span
          className="material-symbols-outlined text-[18px] text-on-surface-variant"
          aria-hidden
        >
          delete
        </span>
        <p className="text-[13.5px]">
          Deleted: <strong>{payload.merchant_name}</strong> ·{" "}
          {Number(payload.amount ?? 0).toLocaleString()}
        </p>
      </div>
    );
  }

  if (proposal.status === "cancelled") {
    return (
      <div className="ui-panel flex items-center gap-2 px-4 py-3 text-on-surface-variant">
        <span
          className="material-symbols-outlined text-[18px] text-on-surface-variant"
          aria-hidden
        >
          do_disturb
        </span>
        <p className="text-[13.5px]">Kept — nothing was deleted.</p>
      </div>
    );
  }

  return (
    <div className="ui-panel overflow-hidden">
      <div className="ui-panel-header">
        <div className="flex min-w-0 items-center gap-2">
          <span
            className="material-symbols-outlined text-[18px] text-error"
            aria-hidden
          >
            delete
          </span>
          <h3 className="ui-panel-title truncate">Delete transaction</h3>
        </div>
        <span className="ui-chip shrink-0 !border-error/40 !text-error">
          Can&apos;t be undone
        </span>
      </div>

      <dl className="grid grid-cols-2 gap-x-3 gap-y-3 px-4 py-4">
        <Detail label="Merchant" value={payload.merchant_name ?? "—"} />
        <Detail
          label="Amount"
          value={Number(payload.amount ?? 0).toLocaleString()}
        />
        <Detail label="Type" value={payload.transaction_type ?? "—"} />
        <Detail
          label="Date"
          value={
            payload.occurred_at
              ? new Date(payload.occurred_at).toLocaleDateString()
              : "—"
          }
        />
      </dl>

      <footer className="flex items-center justify-end gap-2 border-t border-outline-variant px-4 py-3">
        <button
          type="button"
          onClick={() => cancelProposal(proposal.proposalId)}
          disabled={disabled}
          className="ui-btn ui-btn-secondary ui-btn-sm"
        >
          Keep
        </button>
        <button
          type="button"
          onClick={() => void confirmProposal(proposal.proposalId)}
          disabled={disabled}
          className="ui-btn ui-btn-danger ui-btn-sm"
        >
          {proposal.status === "committing" ? "Deleting…" : "Delete"}
        </button>
      </footer>

      {proposal.error ? (
        <p className="border-t border-outline-variant px-4 py-2 text-[13px] text-error">
          {proposal.error}
        </p>
      ) : null}
    </div>
  );
}

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <dt className="ui-label">{label}</dt>
      <dd className="ui-num truncate text-[14px] text-on-surface">{value}</dd>
    </div>
  );
}

function Field({
  label,
  className,
  hint,
  children,
}: {
  label: string;
  className?: string;
  hint?: string | null;
  children: React.ReactNode;
}) {
  return (
    <label className={`flex flex-col gap-1.5 ${className ?? ""}`}>
      <span className="ui-label">
        {label}
        {hint ? (
          <span className="ml-1.5 font-normal">
            ({hint})
          </span>
        ) : null}
      </span>
      {children}
    </label>
  );
}

/** "Jun to Nov 2026", or "Nov 2026 to Apr 2027": the months a spread of
 *  `months` covers, from `startMonth` ("YYYY-MM-DD", any day in it). */
function monthRange(startMonth: string, months: number): string {
  const [year, month] = startMonth.split("-").map(Number);
  const at = (offset: number) => new Date(Date.UTC(year, month - 1 + offset, 1));
  const label = (d: Date, withYear: boolean) =>
    d.toLocaleDateString("en-US", {
      month: "short",
      ...(withYear ? { year: "numeric" } : {}),
      timeZone: "UTC",
    });
  const first = at(0);
  const last = at(months - 1);
  const sameYear = first.getUTCFullYear() === last.getUTCFullYear();
  return `${label(first, !sameYear)} to ${label(last, true)}`;
}
