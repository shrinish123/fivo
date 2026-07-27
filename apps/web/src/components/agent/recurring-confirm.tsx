"use client";

import { useState } from "react";
import type { ProposalCard } from "@fivo/store";
import { useAgentStore } from "@fivo/store";

/**
 * Confirmation card for kind="recurring" proposals.
 *
 * Renders the agent's drafted recurring rule with merchant, amount,
 * frequency, interval, and start date as editable fields. On Save the
 * user-edited values are sent as `edits` to the commit endpoint; on
 * Cancel the proposal flips to "cancelled".
 *
 * After commit, the card collapses into a one-line success crumb.
 */
const INPUT_CLASS =
  "bg-surface-container-high border border-outline-variant/50 rounded-lg " +
  "px-3 py-2 text-on-surface tabular-nums focus:ring-2 focus:ring-primary/40 " +
  "outline-none text-body-medium";

export function RecurringConfirm({ proposal }: { proposal: ProposalCard }) {
  const confirmProposal = useAgentStore((s) => s.confirmProposal);
  const cancelProposal = useAgentStore((s) => s.cancelProposal);

  const payload = proposal.payload as {
    op?: string;
    merchant_name?: string;
    amount?: string;
    transaction_type?: string;
    category_name?: string | null;
    account_name?: string;
    frequency?: string;
    interval?: number;
    start_date?: string;
    description?: string | null;
    changed_fields?: string[];
    previous?: Record<string, unknown>;
  };

  // op="update" amends a rule that already exists and is already running:
  // the merchant and start date are settled facts, only the terms move.
  const isEdit = payload.op === "update";
  const previous = payload.previous ?? {};
  const changed = new Set(payload.changed_fields ?? []);
  const wasHint = (field: string): string | null => {
    if (!isEdit || !changed.has(field)) return null;
    const prior = previous[field];
    return prior === null || prior === undefined ? null : `was ${String(prior)}`;
  };

  const [merchant, setMerchant] = useState(payload.merchant_name ?? "");
  const [amount, setAmount] = useState(payload.amount ?? "");
  const [frequency, setFrequency] = useState(payload.frequency ?? "monthly");
  const [interval, setInterval] = useState(String(payload.interval ?? 1));
  const [startDate, setStartDate] = useState(payload.start_date ?? "");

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
          Recurring rule {isEdit ? "updated" : "saved"}:{" "}
          <strong>{merchant}</strong> · {Number(amount).toLocaleString()} ·{" "}
          {frequency} every {interval}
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
        <p className="text-body-small">Proposal cancelled.</p>
      </div>
    );
  }

  const onSave = () => {
    const edits: Record<string, unknown> = {
      amount: amount.trim(),
      frequency,
      interval: Number(interval),
    };
    // An update can't move the merchant or the start date — the rule is
    // already running under both.
    if (!isEdit) {
      edits.merchant_name = merchant.trim();
      edits.start_date = startDate;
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
          event_repeat
        </span>
        <h3 className="text-title-small font-medium">
          {isEdit ? "Update recurring rule" : "Recurring rule"}
        </h3>
        <span className="ml-auto text-label-small text-on-surface-variant">
          Review &amp; save
        </span>
      </header>

      <div className="px-4 pb-3 grid grid-cols-2 gap-3">
        <Field label="Merchant" className="col-span-2">
          <input
            type="text"
            value={merchant}
            onChange={(e) => setMerchant(e.target.value)}
            disabled={disabled || isEdit}
            className={isEdit ? `${INPUT_CLASS} opacity-60` : INPUT_CLASS}
          />
        </Field>
        <Field label="Amount" hint={wasHint("amount")}>
          <input
            type="text"
            inputMode="decimal"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            disabled={disabled}
            className={INPUT_CLASS}
          />
        </Field>
        {isEdit ? null : (
          <Field label="Type">
            <input
              type="text"
              value={payload.transaction_type ?? "expense"}
              disabled
              className={`${INPUT_CLASS} opacity-60`}
            />
          </Field>
        )}
        <Field label="Frequency" hint={wasHint("frequency")}>
          <select
            value={frequency}
            onChange={(e) => setFrequency(e.target.value)}
            disabled={disabled}
            className={INPUT_CLASS}
          >
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
            <option value="monthly">Monthly</option>
            <option value="yearly">Yearly</option>
          </select>
        </Field>
        <Field label="Interval" hint={wasHint("interval")}>
          <input
            type="number"
            min={1}
            value={interval}
            onChange={(e) => setInterval(e.target.value)}
            disabled={disabled}
            className={INPUT_CLASS}
          />
        </Field>
        {isEdit ? null : (
          <Field label="Start date" className="col-span-2">
            <input
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              disabled={disabled}
              className={INPUT_CLASS}
            />
          </Field>
        )}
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
