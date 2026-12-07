"use client";

/**
 * Workspace right-pane — web-only mirror of the active proposal/result.
 *
 * The Workspace is a READ-ONLY projection of the chat's most recent
 * proposal (in-flight or finalized). Confirm/Cancel buttons live in
 * the inline card only — single source of truth for affordances.
 *
 * Empty state: "Workspace" panel header + helper line.
 * Active state: 3-cell stats strip (Total / Per Month / Months) + month list.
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
    currentTurn?.proposals.at(-1) ?? findMostRecentProposal(messages);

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
  // Kinds without a richer preview (transactions, audits) are fully
  // described by their inline card.
  return <EmptyState helper="Review this one on the card in the chat." />;
}

function findMostRecentProposal(messages: AgentMessage[]): ProposalCard | null {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const last = messages[i].proposals.at(-1);
    if (last) return last;
  }
  return null;
}

function EmptyState({
  helper = "Drafts and previews will appear here. You'll always confirm before anything saves.",
}: {
  helper?: string;
}) {
  return (
    <aside className="ui-panel flex min-h-0 flex-col">
      <div className="ui-panel-header">
        <h2 className="ui-panel-title">Workspace</h2>
      </div>
      <div className="flex flex-1 flex-col items-center justify-center gap-3 px-8 py-12 text-center">
        <span className="material-symbols-outlined text-[28px] text-on-surface-variant" aria-hidden>
          draft
        </span>
        <p className="text-[14px] font-medium text-on-surface">Nothing to review yet</p>
        <p className="ui-meta max-w-[18rem]">{helper}</p>
        <ul className="ui-meta mt-2 space-y-1 text-left text-[12.5px]">
          <li>· New or edited transactions</li>
          <li>· Budgets and recurring rules</li>
          <li>· Expenses spread across months</li>
        </ul>
      </div>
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
    <aside className="ui-panel flex min-h-0 flex-col overflow-hidden">
      <div className="ui-panel-header">
        <div className="flex min-w-0 items-center gap-2">
          <span
            className="material-symbols-outlined text-[18px] text-on-surface-variant"
            aria-hidden
          >
            stacked_line_chart
          </span>
          <h2 className="ui-panel-title truncate">{p.merchant_name}</h2>
        </div>
        {proposal.status === "committed" ? (
          <span className="ui-chip">Executed</span>
        ) : null}
      </div>
      <div className="min-h-0 overflow-y-auto">
        <Tiles>
          <Tile label="Total" value={formatCurrency(total, currency)} />
          <Tile label="Per month" value={formatCurrency(perMonth, currency)} />
          <Tile label="Months" value={String(months)} />
        </Tiles>
        <div className="flex flex-col">
          <h3 className="ui-label px-4 pb-1 pt-3">Schedule</h3>
          <ul className="ui-list">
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
                  className="flex items-center justify-between px-4 py-2 text-[13.5px]"
                >
                  <span className="text-on-surface-variant">{label}</span>
                  <span className="ui-num text-on-surface">
                    {formatCurrency(Number(row.amount), currency)}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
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
    <aside className="ui-panel flex min-h-0 flex-col overflow-hidden">
      <div className="ui-panel-header">
        <div className="flex min-w-0 items-center gap-2">
          <span
            className="material-symbols-outlined text-[18px] text-on-surface-variant"
            aria-hidden
          >
            event_repeat
          </span>
          <h2 className="ui-panel-title truncate">{p.merchant_name}</h2>
        </div>
        {proposal.status === "committed" ? (
          <span className="ui-chip">Executed</span>
        ) : null}
      </div>
      <div className="min-h-0 overflow-y-auto">
        <Tiles>
          <Tile label="Amount" value={formatCurrency(Number(p.amount ?? 0), currency)} />
          <Tile label="Frequency" value={String(p.frequency ?? "")} />
          <Tile label="Interval" value={String(p.interval ?? 1)} />
        </Tiles>
        <dl className="ui-list">
          <Row label="Start date" value={p.start_date ?? ""} />
          <Row label="Category" value={p.category_name ?? "—"} />
          <Row label="Account" value={p.account_name ?? "—"} />
        </dl>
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
    <aside className="ui-panel flex min-h-0 flex-col overflow-hidden">
      <div className="ui-panel-header">
        <div className="flex min-w-0 items-center gap-2">
          <span
            className="material-symbols-outlined text-[18px] text-on-surface-variant"
            aria-hidden
          >
            savings
          </span>
          <h2 className="ui-panel-title truncate">{p.category_name}</h2>
        </div>
        {proposal.status === "committed" ? (
          <span className="ui-chip">Executed</span>
        ) : null}
      </div>
      <div className="min-h-0 overflow-y-auto">
        <Tiles>
          <Tile label="Amount" value={formatCurrency(amount, currency)} />
          <Tile label="Per" value={PERIOD_UNIT[period] ?? period} />
          <Tile label="Per year" value={formatCurrency(perYear, currency)} />
        </Tiles>
        <dl className="ui-list">
          <Row label="Category" value={p.category_name ?? "—"} />
          <Row label="Starts" value={p.start_date ?? "—"} />
        </dl>
      </div>
    </aside>
  );
}

// --- shared chrome ----------------------------------------------------------

// Stats strip: one row of cells split by hairlines, like Home's.
function Tiles({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-3 divide-x divide-outline-variant border-b border-outline-variant">
      {children}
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

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-3 px-4 py-2 text-[13.5px]">
      <dt className="text-on-surface-variant">{label}</dt>
      <dd className="ui-num truncate text-on-surface">{value}</dd>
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
