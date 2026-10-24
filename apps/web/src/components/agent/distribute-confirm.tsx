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
const INPUT_CLASS = "ui-input ui-num disabled:cursor-not-allowed disabled:opacity-60";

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
      <div className="ui-panel flex items-center gap-2 px-4 py-3 text-on-surface">
        <span
          className="material-symbols-outlined text-[18px] text-on-surface-variant"
          aria-hidden
        >
          check_circle
        </span>
        <p className="text-[13.5px]">
          Distributed: <strong>{payload.merchant_name}</strong> ·{" "}
          {formatCurrency(total, currency)} across {months} months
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
        <p className="text-[13.5px]">Distribution cancelled.</p>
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
    <div className="ui-panel overflow-hidden">
      <div className="ui-panel-header">
        <div className="flex min-w-0 items-center gap-2">
          <span
            className="material-symbols-outlined text-[18px] text-on-surface-variant"
            aria-hidden
          >
            stacked_line_chart
          </span>
          <h3 className="ui-panel-title truncate">
            Distribute {payload.merchant_name}
          </h3>
        </div>
        <span className="ui-chip shrink-0">Review &amp; save</span>
      </div>

      <div className="grid grid-cols-3 divide-x divide-outline-variant border-b border-outline-variant">
        <Tile label="Total" value={formatCurrency(total, currency)} />
        <Tile label="Per month" value={formatCurrency(perMonth, currency)} />
        <Tile label="Months" value={String(months)} />
      </div>

      <div className="grid grid-cols-2 gap-3 px-4 py-4">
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
          <div className="ui-meta ui-num text-center">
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

      <details className="border-t border-outline-variant">
        <summary className="ui-meta cursor-pointer px-4 py-2.5 hover:text-on-surface">
          Preview schedule
        </summary>
        <ul className="ui-list max-h-40 overflow-y-auto border-t border-outline-variant">
          {buildPreview(startMonth, months, total, currency).map((row) => (
            <li
              key={row.month}
              className="flex items-center justify-between px-4 py-2 text-[13.5px]"
            >
              <span className="text-on-surface-variant">{row.label}</span>
              <span className="ui-num text-on-surface">{row.amount}</span>
            </li>
          ))}
        </ul>
      </details>

      <footer className="flex items-center justify-end gap-2 border-t border-outline-variant px-4 py-3">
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
          {proposal.status === "committing" ? "Saving…" : "Save"}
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

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0 px-4 py-3">
      <p className="ui-label">{label}</p>
      <p className="ui-num mt-1 truncate text-[16px] font-semibold tracking-[-0.01em] text-on-surface">
        {value}
      </p>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="ui-label">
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
      <div className="ui-panel flex items-center gap-2 px-4 py-3 text-on-surface">
        <span
          className="material-symbols-outlined text-[18px] text-on-surface-variant"
          aria-hidden
        >
          check_circle
        </span>
        <p className="text-[13.5px]">
          Undone: <strong>{payload.merchant_name}</strong> is back in{" "}
          {restoreLabel}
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
          Kept — the distribution is unchanged.
        </p>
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
            undo
          </span>
          <h3 className="ui-panel-title truncate">
            Undo distribution · {payload.merchant_name}
          </h3>
        </div>
      </div>

      <p className="px-4 py-4 text-[14px] leading-relaxed text-on-surface-variant">
        The full {formatCurrency(total, currency)} moves back into{" "}
        <strong className="text-on-surface">{restoreLabel}</strong>, and the{" "}
        {payload.months ?? 0} monthly slices are removed. Budgets for those
        months will drop accordingly.
      </p>

      <footer className="flex items-center justify-end gap-2 border-t border-outline-variant px-4 py-3">
        <button
          type="button"
          onClick={() => cancelProposal(proposal.proposalId)}
          disabled={disabled}
          className="ui-btn ui-btn-secondary ui-btn-sm"
        >
          Keep spread
        </button>
        <button
          type="button"
          onClick={() => void confirmProposal(proposal.proposalId)}
          disabled={disabled}
          className="ui-btn ui-btn-primary ui-btn-sm"
        >
          {proposal.status === "committing" ? "Undoing…" : "Undo"}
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
