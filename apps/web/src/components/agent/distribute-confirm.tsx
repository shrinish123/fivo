"use client";

import { useMemo, useState } from "react";

import type { ProposalCard } from "@fivo/store";
import { useAgentStore } from "@fivo/store";

import { useUser } from "@/components/user-provider";

/**
 * Confirmation card for kind="distribute" proposals.
 *
 * User can adjust the number of months and the start month before
 * committing. The schedule list updates client-side so the user can see
 * the per-month breakdown live; the actual allocations get computed
 * server-side by distribution_service.set_distribution on commit.
 */
const INPUT_CLASS =
  "bg-surface-container-high border border-outline-variant/50 rounded-lg " +
  "px-3 py-2 text-on-surface tabular-nums focus:ring-2 focus:ring-primary/40 " +
  "outline-none text-body-medium";

export function DistributeConfirm({ proposal }: { proposal: ProposalCard }) {
  const payload = proposal.payload as { op?: string };
  if (payload.op === "clear") {
    return <ClearDistributionConfirm proposal={proposal} />;
  }
  return <SetDistributionConfirm proposal={proposal} />;
}

function SetDistributionConfirm({ proposal }: { proposal: ProposalCard }) {
  const confirmProposal = useAgentStore((s) => s.confirmProposal);
  const cancelProposal = useAgentStore((s) => s.cancelProposal);
  const { user } = useUser();
  const currency = user?.preferred_currency ?? "";

  const payload = proposal.payload as {
    merchant_name?: string;
    total?: string;
    months?: number;
    start_month?: string;
    per_month?: string;
    transaction_id?: string;
  };

  const [months, setMonths] = useState<number>(payload.months ?? 6);
  const [startMonth, setStartMonth] = useState<string>(
    payload.start_month ?? "",
  );

  const total = Number(payload.total ?? 0);
  const perMonth = useMemo(() => (months > 0 ? total / months : 0), [
    total,
    months,
  ]);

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
          Distributed: <strong>{payload.merchant_name}</strong> ·{" "}
          {formatCurrency(total, currency)} across {months} months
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
        <p className="text-body-small">Distribution cancelled.</p>
      </div>
    );
  }

  const onSave = () => {
    void confirmProposal(proposal.proposalId, {
      months,
      start_month: startMonth,
    });
  };

  return (
    <div className="rounded-2xl border border-outline-variant bg-surface-container overflow-hidden">
      <header className="px-4 pt-3 pb-2 flex items-center gap-2">
        <span
          className="material-symbols-outlined text-base text-primary"
          aria-hidden
        >
          stacked_line_chart
        </span>
        <h3 className="text-title-small font-medium flex-1 truncate">
          Distribute {payload.merchant_name}
        </h3>
        <span className="text-label-small text-on-surface-variant">
          Review &amp; save
        </span>
      </header>

      <div className="px-4 pb-3 grid grid-cols-3 gap-3">
        <Tile label="Total" value={formatCurrency(total, currency)} />
        <Tile label="Per month" value={formatCurrency(perMonth, currency)} />
        <Tile label="Months" value={String(months)} />
      </div>

      <div className="px-4 pb-3 grid grid-cols-2 gap-3">
        <Field label="Months">
          <input
            type="range"
            min={2}
            max={24}
            step={1}
            value={months}
            onChange={(e) => setMonths(Number(e.target.value))}
            disabled={disabled}
            aria-label="Months to spread over"
            className="w-full"
          />
          <div className="text-label-small text-on-surface-variant text-center mt-1">
            {months} month{months === 1 ? "" : "s"}
          </div>
        </Field>
        <Field label="Start month">
          <input
            type="month"
            value={startMonth ? startMonth.slice(0, 7) : ""}
            onChange={(e) =>
              setStartMonth(e.target.value ? `${e.target.value}-01` : "")
            }
            disabled={disabled}
            className={INPUT_CLASS}
          />
        </Field>
      </div>

      <details className="border-t border-outline-variant px-4 py-2">
        <summary className="cursor-pointer text-body-small text-on-surface-variant">
          Preview schedule
        </summary>
        <ul className="mt-2 max-h-40 overflow-y-auto divide-y divide-outline-variant/40">
          {buildPreview(startMonth, months, total, currency).map((row) => (
            <li
              key={row.month}
              className="py-1 flex items-center justify-between text-body-small"
            >
              <span className="text-on-surface-variant">{row.label}</span>
              <span className="tabular-nums">{row.amount}</span>
            </li>
          ))}
        </ul>
      </details>

      <footer className="px-4 py-3 flex items-center justify-end gap-2 border-t border-outline-variant bg-surface-container-low">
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
          {proposal.status === "committing" ? "Saving…" : "Save"}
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

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-surface-container-low rounded-lg px-3 py-2 border border-outline-variant/40">
      <p className="text-label-small text-on-surface-variant uppercase tracking-wide">
        {label}
      </p>
      <p className="text-body-medium font-medium tabular-nums">{value}</p>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-label-small text-on-surface-variant uppercase tracking-wide">
        {label}
      </span>
      {children}
    </label>
  );
}

function buildPreview(
  startMonthIso: string,
  months: number,
  total: number,
  currency: string,
): { month: string; label: string; amount: string }[] {
  if (!startMonthIso || !months || total <= 0) return [];
  const perMonth = Math.round((total / months) * 100) / 100;
  const lastRemainder = Math.round((total - perMonth * (months - 1)) * 100) / 100;
  const start = new Date(`${startMonthIso}T00:00:00Z`);
  if (Number.isNaN(start.getTime())) return [];
  return Array.from({ length: months }).map((_, i) => {
    const d = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + i, 1));
    const month = d.toISOString().slice(0, 7);
    return {
      month,
      label: d.toLocaleDateString(undefined, { year: "numeric", month: "short" }),
      amount: formatCurrency(i === months - 1 ? lastRemainder : perMonth, currency),
    };
  });
}

/**
 * op="clear" — undo a spread. There is nothing to configure: the whole
 * amount goes back to the month the purchase actually happened in, so
 * this renders as a statement of consequence, not a form.
 */
function ClearDistributionConfirm({ proposal }: { proposal: ProposalCard }) {
  const confirmProposal = useAgentStore((s) => s.confirmProposal);
  const cancelProposal = useAgentStore((s) => s.cancelProposal);
  const { user } = useUser();
  const currency = user?.preferred_currency ?? "";

  const payload = proposal.payload as {
    merchant_name?: string;
    total?: string;
    months?: number;
    restore_month?: string;
  };

  const total = Number(payload.total ?? 0);
  const restoreLabel = payload.restore_month
    ? new Date(`${payload.restore_month}T00:00:00`).toLocaleDateString(
        undefined,
        { year: "numeric", month: "long" },
      )
    : "its original month";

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
          Undone: <strong>{payload.merchant_name}</strong> is back in{" "}
          {restoreLabel}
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
          Kept — the distribution is unchanged.
        </p>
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
          undo
        </span>
        <h3 className="text-title-small font-medium flex-1 truncate">
          Undo distribution · {payload.merchant_name}
        </h3>
      </header>

      <p className="px-4 pb-3 text-body-medium text-on-surface-variant">
        The full {formatCurrency(total, currency)} moves back into{" "}
        <strong className="text-on-surface">{restoreLabel}</strong>, and the{" "}
        {payload.months ?? 0} monthly slices are removed. Budgets for those
        months will drop accordingly.
      </p>

      <footer className="px-4 py-3 flex items-center justify-end gap-2 border-t border-outline-variant bg-surface-container-low">
        <button
          type="button"
          onClick={() => cancelProposal(proposal.proposalId)}
          disabled={disabled}
          className="text-body-small px-3 py-1.5 rounded-full text-on-surface-variant hover:bg-surface-container-high disabled:opacity-40"
        >
          Keep spread
        </button>
        <button
          type="button"
          onClick={() => void confirmProposal(proposal.proposalId)}
          disabled={disabled}
          className="text-body-small px-4 py-1.5 rounded-full bg-primary text-on-primary disabled:opacity-40"
        >
          {proposal.status === "committing" ? "Undoing…" : "Undo"}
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

function formatCurrency(amount: number, currency: string): string {
  try {
    const fmt = currency
      ? new Intl.NumberFormat(undefined, {
          style: "currency",
          currency,
          maximumFractionDigits: 0,
        })
      : new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
    return fmt.format(amount);
  } catch {
    return amount.toFixed(0);
  }
}
