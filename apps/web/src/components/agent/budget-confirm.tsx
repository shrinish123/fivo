"use client";

import { useState } from "react";

import type { ProposalCard } from "@fivo/store";
import { useAgentStore } from "@fivo/store";

/**
 * Confirmation card for kind="budget" proposals.
 *
 * Smaller than the transaction/recurring cards: a budget is only an
 * amount and a cadence, and the category is fixed at propose time.
 *
 * A draft is either a new budget (op "create") or a new amount for the
 * budget the category already has (op "update"). A change edits only the
 * amount: the period and start date belong to the budget that exists.
 */
const INPUT_CLASS = "ui-input ui-num disabled:cursor-not-allowed disabled:opacity-60";

const PERIOD_LABEL: Record<string, string> = {
  monthly: "month",
  quarterly: "quarter",
  yearly: "year",
};

export function BudgetConfirm({ proposal }: { proposal: ProposalCard }) {
  const confirmProposal = useAgentStore((s) => s.confirmProposal);
  const cancelProposal = useAgentStore((s) => s.cancelProposal);

  const payload = proposal.payload as {
    op?: string;
    category_name?: string;
    amount?: string;
    period?: string;
    start_date?: string;
    previous_amount?: string | null;
  };
  const isChange = payload.op === "update";

  const [amount, setAmount] = useState(payload.amount ?? "");
  const [period, setPeriod] = useState(payload.period ?? "monthly");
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
          {isChange ? "Budget changed" : "Budget set"}:{" "}
          <strong>{payload.category_name}</strong> ·{" "}
          {Number(amount).toLocaleString()} per{" "}
          {PERIOD_LABEL[period] ?? period}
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
        <p className="text-[13.5px]">Budget cancelled.</p>
      </div>
    );
  }

  return (
    <div className="ui-panel overflow-hidden">
      <div className="ui-panel-header">
        <div className="flex min-w-0 items-center gap-2">
          <span
            className="material-symbols-outlined text-[18px] text-on-surface-variant"
            aria-hidden
          >
            savings
          </span>
          <h3 className="ui-panel-title truncate">
            {isChange ? "Change budget" : "Budget"} ·{" "}
            {payload.category_name ?? "Category"}
          </h3>
        </div>
        <span className="ui-chip shrink-0">Review &amp; save</span>
      </div>

      <div className="grid grid-cols-2 gap-3 px-4 py-4">
        <Field label="Amount">
          <input
            type="text"
            inputMode="decimal"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            disabled={disabled}
            className={INPUT_CLASS}
          />
        </Field>
        {isChange ? (
          <Field label="Now">
            <p className="ui-num py-2 text-[14px] text-on-surface-variant">
              {Number(payload.previous_amount ?? 0).toLocaleString()} per{" "}
              {PERIOD_LABEL[period] ?? period}
            </p>
          </Field>
        ) : null}
        <Field label="Period" hidden={isChange}>
          <select
            value={period}
            onChange={(e) => setPeriod(e.target.value)}
            disabled={disabled}
            className={INPUT_CLASS}
          >
            <option value="monthly">Monthly</option>
            <option value="quarterly">Quarterly</option>
            <option value="yearly">Yearly</option>
          </select>
        </Field>
        <Field label="Starts" className="col-span-2" hidden={isChange}>
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            disabled={disabled}
            className={INPUT_CLASS}
          />
        </Field>
      </div>

      <footer className="flex items-center justify-between gap-3 border-t border-outline-variant px-4 py-3">
        <p className="ui-meta ui-num truncate">
          {Number(amount || 0).toLocaleString()} per{" "}
          {PERIOD_LABEL[period] ?? period}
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
            onClick={() =>
              void confirmProposal(
                proposal.proposalId,
                isChange
                  ? { amount: amount.trim() }
                  : { amount: amount.trim(), period, start_date: startDate },
              )
            }
            disabled={disabled}
            className="ui-btn ui-btn-primary ui-btn-sm"
          >
            {proposal.status === "committing" ? "Saving…" : "Save"}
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
  hidden,
  children,
}: {
  label: string;
  className?: string;
  hidden?: boolean;
  children: React.ReactNode;
}) {
  if (hidden) return null;
  return (
    <label className={`flex flex-col gap-1.5 ${className ?? ""}`}>
      <span className="ui-label">
        {label}
      </span>
      {children}
    </label>
  );
}
