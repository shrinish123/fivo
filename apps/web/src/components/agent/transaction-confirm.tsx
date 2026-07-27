"use client";

import { useState } from "react";

import type { ProposalCard } from "@fivo/store";
import { useAgentStore } from "@fivo/store";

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
const INPUT_CLASS =
  "bg-surface-container-high border border-outline-variant/50 rounded-lg " +
  "px-3 py-2 text-on-surface tabular-nums focus:ring-2 focus:ring-primary/40 " +
  "outline-none text-body-medium";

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
  // The backend stores occurred_at as full ISO; the date input wants YYYY-MM-DD.
  const [occurredDate, setOccurredDate] = useState(
    payload.occurred_at ? payload.occurred_at.slice(0, 10) : "",
  );
  const [description, setDescription] = useState(payload.description ?? "");
  const [payment, setPayment] = useState(payload.payment_method ?? "card");

  const disabled =
    proposal.status === "committing" ||
    proposal.status === "committed" ||
    proposal.status === "cancelling" ||
    proposal.status === "cancelled";

  if (proposal.status === "committed") {
    return (
      <div className="flex items-center gap-2 px-4 py-3 rounded-xl border border-outline-variant bg-tertiary-container/40 text-on-tertiary-container">
        <span className="material-symbols-outlined text-base" aria-hidden>
          check_circle
        </span>
        <p className="text-body-small">
          {isEdit ? "Updated" : "Saved"}: <strong>{merchant}</strong> ·{" "}
          {Number(amount).toLocaleString()} ({txType})
        </p>
      </div>
    );
  }

  if (proposal.status === "cancelled") {
    return (
      <div className="flex items-center gap-2 px-4 py-3 rounded-xl border border-outline-variant bg-surface-container text-on-surface-variant">
        <span className="material-symbols-outlined text-base" aria-hidden>
          do_disturb
        </span>
        <p className="text-body-small">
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
      // The backend expects occurred_at as ISO. Convert YYYY-MM-DD to noon
      // UTC so the timezone-agnostic date selection lands on the intended day.
      edits.occurred_at = occurredDate
        ? `${occurredDate}T12:00:00+00:00`
        : payload.occurred_at;
    }
    void confirmProposal(proposal.proposalId, edits);
  };

  return (
    <div className="rounded-2xl border border-outline-variant bg-surface-container overflow-hidden">
      <header className="px-4 pt-3 pb-2 flex items-center gap-2">
        <span
          className="material-symbols-outlined text-base text-primary"
          aria-hidden
        >
          receipt_long
        </span>
        <h3 className="text-title-small font-medium">
          {isEdit
            ? "Edit transaction"
            : txType === "income"
              ? "Income"
              : "Transaction"}
        </h3>
        <span className="ml-auto text-label-small text-on-surface-variant">
          Review &amp; save
        </span>
      </header>

      <div className="px-4 pb-3 grid grid-cols-2 gap-3">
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

      <footer className="px-4 py-3 flex items-center justify-between border-t border-outline-variant bg-surface-container-low">
        <p className="text-label-small text-on-surface-variant">
          {payload.category_name ? `${payload.category_name} · ` : ""}
          {payload.account_name ?? "Account"}
        </p>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => cancelProposal(proposal.proposalId)}
            disabled={disabled}
            className="text-body-small px-3 py-1.5 rounded-full text-on-surface-variant hover:bg-surface-container-high disabled:opacity-40"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onSave}
            disabled={disabled}
            className="text-body-small px-4 py-1.5 rounded-full bg-primary text-on-primary disabled:opacity-40"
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
        <p className="px-4 py-2 text-body-small text-error border-t border-outline-variant">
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
      <div className="flex items-center gap-2 px-4 py-3 rounded-xl border border-outline-variant bg-surface-container text-on-surface-variant">
        <span className="material-symbols-outlined text-base" aria-hidden>
          delete
        </span>
        <p className="text-body-small">
          Deleted: <strong>{payload.merchant_name}</strong> ·{" "}
          {Number(payload.amount ?? 0).toLocaleString()}
        </p>
      </div>
    );
  }

  if (proposal.status === "cancelled") {
    return (
      <div className="flex items-center gap-2 px-4 py-3 rounded-xl border border-outline-variant bg-surface-container text-on-surface-variant">
        <span className="material-symbols-outlined text-base" aria-hidden>
          do_disturb
        </span>
        <p className="text-body-small">Kept — nothing was deleted.</p>
      </div>
    );
  }

  return (
    <div className="rounded-2xl border border-error/40 bg-error-container/20 overflow-hidden">
      <header className="px-4 pt-3 pb-2 flex items-center gap-2">
        <span
          className="material-symbols-outlined text-base text-error"
          aria-hidden
        >
          delete
        </span>
        <h3 className="text-title-small font-medium">Delete transaction</h3>
        <span className="ml-auto text-label-small text-on-surface-variant">
          Can&apos;t be undone
        </span>
      </header>

      <dl className="px-4 pb-3 grid grid-cols-2 gap-y-2">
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

      <footer className="px-4 py-3 flex items-center justify-end gap-2 border-t border-outline-variant bg-surface-container-low">
        <button
          type="button"
          onClick={() => cancelProposal(proposal.proposalId)}
          disabled={disabled}
          className="text-body-small px-3 py-1.5 rounded-full text-on-surface-variant hover:bg-surface-container-high disabled:opacity-40"
        >
          Keep
        </button>
        <button
          type="button"
          onClick={() => void confirmProposal(proposal.proposalId)}
          disabled={disabled}
          className="text-body-small px-4 py-1.5 rounded-full bg-error text-on-error disabled:opacity-40"
        >
          {proposal.status === "committing" ? "Deleting…" : "Delete"}
        </button>
      </footer>

      {proposal.error ? (
        <p className="px-4 py-2 text-body-small text-error border-t border-outline-variant">
          {proposal.error}
        </p>
      ) : null}
    </div>
  );
}

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-label-small text-on-surface-variant uppercase tracking-wide">
        {label}
      </dt>
      <dd className="text-body-medium text-on-surface tabular-nums">{value}</dd>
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
    <label className={`flex flex-col gap-1 ${className ?? ""}`}>
      <span className="text-label-small text-on-surface-variant uppercase tracking-wide">
        {label}
        {hint ? (
          <span className="ml-1.5 normal-case tracking-normal text-on-surface-variant/70">
            ({hint})
          </span>
        ) : null}
      </span>
      {children}
    </label>
  );
}
