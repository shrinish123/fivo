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
const INPUT_CLASS = "ui-input ui-num disabled:cursor-not-allowed disabled:opacity-60";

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
      <div className="ui-panel flex items-center gap-2 px-4 py-3 text-on-surface">
        <span
          className="material-symbols-outlined text-[18px] text-on-surface-variant"
          aria-hidden
        >
          check_circle
        </span>
        <p className="text-[13.5px]">
          Recurring rule {isEdit ? "updated" : "saved"}:{" "}
          <strong>{merchant}</strong> · {Number(amount).toLocaleString()} ·{" "}
          {frequency} every {interval}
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
        <p className="text-[13.5px]">Proposal cancelled.</p>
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
    <div className="ui-panel overflow-hidden">
      <div className="ui-panel-header">
        <div className="flex min-w-0 items-center gap-2">
          <span
            className="material-symbols-outlined text-[18px] text-on-surface-variant"
            aria-hidden
          >
            event_repeat
          </span>
          <h3 className="ui-panel-title truncate">
            {isEdit ? "Update recurring rule" : "Recurring rule"}
          </h3>
        </div>
        <span className="ui-chip shrink-0">Review &amp; save</span>
      </div>

      <div className="grid grid-cols-2 gap-3 px-4 py-4">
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
