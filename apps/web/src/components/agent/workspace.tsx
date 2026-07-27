"use client";

/**
 * Workspace right-pane — web-only mirror of the active proposal/result.
 *
 * The Workspace is a READ-ONLY projection of the chat's most recent
 * proposal (in-flight or finalized). Confirm/Cancel buttons live in
 * the inline card only — single source of truth for affordances.
 *
 * Empty state: sparkle icon + "Workspace" + helper.
 * Active state: 3 metric tiles (Total / Per Month / Months) + month list.
 * Committed state: same layout with "Executed" badge.
 */
import type { AgentMessage, ProposalCard } from "@fivo/store";
import { useAgentStore } from "@fivo/store";

import { useUser } from "@/components/user-provider";

export function Workspace() {
  const messages = useAgentStore((s) => s.messages);
  const currentTurn = useAgentStore((s) => s.currentTurn);

  // The workspace mirrors whichever proposal is "active": the in-flight
  // one if there is one, otherwise the most recent finalized proposal.
  const active: ProposalCard | null =
    currentTurn?.proposal ?? findMostRecentProposal(messages);

  if (!active) {
    return <EmptyState />;
  }
  if (active.kind === "distribute") {
    // An op="clear" payload has no schedule to mirror — the pane would be
    // three empty tiles. The inline card carries the whole story there.
    if ((active.payload as { op?: string }).op === "clear") {
      return (
        <EmptyState helper="Undoing a distribution — review it in the chat." />
      );
    }
    return <DistributeWorkspace proposal={active} />;
  }
  if (active.kind === "recurring") {
    return <RecurringWorkspace proposal={active} />;
  }
  if (active.kind === "budget") {
    return <BudgetWorkspace proposal={active} />;
  }
  return <EmptyState helper={`Workspace for ${active.kind} is not yet built.`} />;
}

function findMostRecentProposal(messages: AgentMessage[]): ProposalCard | null {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    if (messages[i].proposal) return messages[i].proposal;
  }
  return null;
}

function EmptyState({
  helper = "Drafts and previews will appear here. You'll always confirm before anything saves.",
}: {
  helper?: string;
}) {
  return (
    <aside className="rounded-3xl border border-outline-variant bg-surface-container-low p-6 flex flex-col items-center text-center gap-3 h-full">
      <span
        className="material-symbols-outlined text-3xl text-primary"
        aria-hidden
      >
        auto_awesome
      </span>
      <h2 className="text-title-medium font-medium">Workspace</h2>
      <p className="text-body-small text-on-surface-variant max-w-xs">
        {helper}
      </p>
    </aside>
  );
}

// --- distribute -------------------------------------------------------------

function DistributeWorkspace({ proposal }: { proposal: ProposalCard }) {
  const { user } = useUser();
  const currency = user?.preferred_currency ?? "";
  const p = proposal.payload as {
    merchant_name?: string;
    total?: string;
    months?: number;
    per_month?: string;
    schedule?: { period_start: string; amount: string }[];
  };
  const total = Number(p.total ?? 0);
  const months = p.months ?? 0;
  const perMonth = Number(p.per_month ?? 0);
  const schedule = p.schedule ?? [];
  return (
    <aside className="rounded-3xl border border-outline-variant bg-surface-container-low p-5 flex flex-col gap-4 h-full overflow-y-auto">
      <header className="flex items-center gap-2">
        <span
          className="material-symbols-outlined text-base text-primary"
          aria-hidden
        >
          stacked_line_chart
        </span>
        <h2 className="text-title-medium font-medium flex-1 truncate">
          {p.merchant_name}
        </h2>
        {proposal.status === "committed" ? (
          <span className="text-label-small px-2 py-0.5 rounded-full bg-tertiary-container text-on-tertiary-container">
            Executed
          </span>
        ) : null}
      </header>
      <div className="grid grid-cols-3 gap-3">
        <Tile label="Total" value={formatCurrency(total, currency)} />
        <Tile label="Per month" value={formatCurrency(perMonth, currency)} />
        <Tile label="Months" value={String(months)} />
      </div>
      <div className="flex flex-col gap-1 text-body-small">
        <h3 className="text-label-small text-on-surface-variant uppercase tracking-wide">
          Schedule
        </h3>
        <ul className="divide-y divide-outline-variant/40">
          {schedule.map((row) => {
            const d = new Date(`${row.period_start}T00:00:00Z`);
            const label = Number.isNaN(d.getTime())
              ? row.period_start
              : d.toLocaleDateString(undefined, {
                  year: "numeric",
                  month: "short",
                });
            return (
              <li
                key={row.period_start}
                className="py-1.5 flex items-center justify-between"
              >
                <span className="text-on-surface-variant">{label}</span>
                <span className="tabular-nums">
                  {formatCurrency(Number(row.amount), currency)}
                </span>
              </li>
            );
          })}
        </ul>
      </div>
    </aside>
  );
}

// --- recurring --------------------------------------------------------------

function RecurringWorkspace({ proposal }: { proposal: ProposalCard }) {
  const { user } = useUser();
  const currency = user?.preferred_currency ?? "";
  const p = proposal.payload as {
    merchant_name?: string;
    amount?: string;
    frequency?: string;
    interval?: number;
    start_date?: string;
    category_name?: string | null;
    account_name?: string | null;
  };
  return (
    <aside className="rounded-3xl border border-outline-variant bg-surface-container-low p-5 flex flex-col gap-4 h-full overflow-y-auto">
      <header className="flex items-center gap-2">
        <span
          className="material-symbols-outlined text-base text-primary"
          aria-hidden
        >
          event_repeat
        </span>
        <h2 className="text-title-medium font-medium flex-1 truncate">
          {p.merchant_name}
        </h2>
        {proposal.status === "committed" ? (
          <span className="text-label-small px-2 py-0.5 rounded-full bg-tertiary-container text-on-tertiary-container">
            Executed
          </span>
        ) : null}
      </header>
      <div className="grid grid-cols-3 gap-3">
        <Tile label="Amount" value={formatCurrency(Number(p.amount ?? 0), currency)} />
        <Tile label="Frequency" value={String(p.frequency ?? "")} />
        <Tile label="Interval" value={String(p.interval ?? 1)} />
      </div>
      <div className="text-body-small text-on-surface-variant flex flex-col gap-1">
        <Row label="Start date" value={p.start_date ?? ""} />
        <Row label="Category" value={p.category_name ?? "—"} />
        <Row label="Account" value={p.account_name ?? "—"} />
      </div>
    </aside>
  );
}

// --- budget -----------------------------------------------------------------

const PERIOD_UNIT: Record<string, string> = {
  monthly: "month",
  quarterly: "quarter",
  yearly: "year",
};

function BudgetWorkspace({ proposal }: { proposal: ProposalCard }) {
  const { user } = useUser();
  const currency = user?.preferred_currency ?? "";
  const p = proposal.payload as {
    category_name?: string;
    amount?: string;
    period?: string;
    start_date?: string;
  };
  const amount = Number(p.amount ?? 0);
  const period = p.period ?? "monthly";
  // A budget's whole point is the run rate, so surface the annualised
  // figure — it's the number that makes "8,000 a month" land.
  const perYear =
    period === "monthly"
      ? amount * 12
      : period === "quarterly"
        ? amount * 4
        : amount;
  return (
    <aside className="rounded-3xl border border-outline-variant bg-surface-container-low p-5 flex flex-col gap-4 h-full overflow-y-auto">
      <header className="flex items-center gap-2">
        <span
          className="material-symbols-outlined text-base text-primary"
          aria-hidden
        >
          savings
        </span>
        <h2 className="text-title-medium font-medium flex-1 truncate">
          {p.category_name}
        </h2>
        {proposal.status === "committed" ? (
          <span className="text-label-small px-2 py-0.5 rounded-full bg-tertiary-container text-on-tertiary-container">
            Executed
          </span>
        ) : null}
      </header>
      <div className="grid grid-cols-3 gap-3">
        <Tile label="Amount" value={formatCurrency(amount, currency)} />
        <Tile label="Per" value={PERIOD_UNIT[period] ?? period} />
        <Tile label="Per year" value={formatCurrency(perYear, currency)} />
      </div>
      <div className="text-body-small text-on-surface-variant flex flex-col gap-1">
        <Row label="Category" value={p.category_name ?? "—"} />
        <Row label="Starts" value={p.start_date ?? "—"} />
      </div>
    </aside>
  );
}

// --- shared chrome ----------------------------------------------------------

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-surface-container rounded-lg px-3 py-2 border border-outline-variant/40">
      <p className="text-label-small text-on-surface-variant uppercase tracking-wide">
        {label}
      </p>
      <p className="text-body-medium font-medium tabular-nums truncate">{value}</p>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-on-surface-variant">{label}</span>
      <span className="text-on-surface tabular-nums">{value}</span>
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
