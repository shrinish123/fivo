"use client";

import { useState } from "react";

import type { ProposalCard } from "@fivo/store";
import { useAgentStore } from "@fivo/store";

/**
 * Confirmation card for kind="budget" proposals.
 *
 * Smaller than the transaction/recurring cards — a budget is only an
 * amount and a cadence, and the category is fixed at propose time
 * (the tool refuses to draft one for a category that already has an
 * active budget, so re-picking the category here would just re-open that
 * conflict at commit).
 */
const INPUT_CLASS =
  "bg-surface-container-high border border-outline-variant/50 rounded-lg " +
  "px-3 py-2 text-on-surface tabular-nums focus:ring-2 focus:ring-primary/40 " +
  "outline-none text-body-medium";

const PERIOD_LABEL: Record<string, string> = {
  monthly: "month",
  quarterly: "quarter",
  yearly: "year",
};

export function BudgetConfirm({ proposal }: { proposal: ProposalCard }) {
  const confirmProposal = useAgentStore((s) => s.confirmProposal);
  const cancelProposal = useAgentStore((s) => s.cancelProposal);

  const payload = proposal.payload as {
    category_name?: string;
    amount?: string;
    period?: string;
    start_date?: string;
  };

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
      <div className="flex items-center gap-2 px-4 py-3 rounded-xl border border-outline-variant bg-tertiary-container/40 text-on-tertiary-container">
        <span className="material-symbols-outlined text-base" aria-hidden>
          check_circle
        </span>
        <p className="text-body-small">
          Budget set: <strong>{payload.category_name}</strong> ·{" "}
          {Number(amount).toLocaleString()} per{" "}
          {PERIOD_LABEL[period] ?? period}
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
        <p className="text-body-small">Budget cancelled.</p>
      </div>
    );
  }

  return (
    <div className="rounded-2xl border border-outline-variant bg-surface-container overflow-hidden">
      <header className="px-4 pt-3 pb-2 flex items-center gap-2">
        <span
          className="material-symbols-outlined text-base text-primary"
          aria-hidden
        >
          savings
        </span>
        <h3 className="text-title-small font-medium">
          Budget · {payload.category_name ?? "Category"}
        </h3>
        <span className="ml-auto text-label-small text-on-surface-variant">
          Review &amp; save
        </span>
      </header>

      <div className="px-4 pb-3 grid grid-cols-2 gap-3">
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
        <Field label="Period">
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
        <Field label="Starts" className="col-span-2">
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            disabled={disabled}
            className={INPUT_CLASS}
          />
        </Field>
      </div>

      <footer className="px-4 py-3 flex items-center justify-between border-t border-outline-variant bg-surface-container-low">
        <p className="text-label-small text-on-surface-variant">
          {Number(amount || 0).toLocaleString()} per{" "}
          {PERIOD_LABEL[period] ?? period}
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
            onClick={() =>
              void confirmProposal(proposal.proposalId, {
                amount: amount.trim(),
                period,
                start_date: startDate,
              })
            }
            disabled={disabled}
            className="text-body-small px-4 py-1.5 rounded-full bg-primary text-on-primary disabled:opacity-40"
          >
            {proposal.status === "committing" ? "Saving…" : "Save"}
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
  children,
}: {
  label: string;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <label className={`flex flex-col gap-1 ${className ?? ""}`}>
      <span className="text-label-small text-on-surface-variant uppercase tracking-wide">
        {label}
      </span>
      {children}
    </label>
  );
}
