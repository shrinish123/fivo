"use client";

/**
 * Confirmation card for kind="audit" proposals.
 *
 * Batch pause/cancel of recurring rules. The card pre-checks all items
 * the agent picked; the user can uncheck any they want to keep. On Save
 * we send the (possibly trimmed) recurring_ids list as edits.
 */
import { useState } from "react";

import type { ProposalCard } from "@fivo/store";
import { useAgentStore } from "@fivo/store";

import { useUser } from "@/components/user-provider";

type AuditItem = {
  id: string;
  merchant: string;
  amount: string;
  frequency: string;
  interval: number;
  is_active: boolean;
};

export function AuditConfirm({ proposal }: { proposal: ProposalCard }) {
  const confirmProposal = useAgentStore((s) => s.confirmProposal);
  const cancelProposal = useAgentStore((s) => s.cancelProposal);
  const { user } = useUser();
  const currency = user?.preferred_currency ?? "";

  const payload = proposal.payload as {
    action?: "pause" | "cancel";
    items?: AuditItem[];
  };
  const action = payload.action ?? "pause";
  const items = payload.items ?? [];

  const [selected, setSelected] = useState<Set<string>>(
    () => new Set(items.map((i) => i.id)),
  );

  const toggle = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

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
          {action === "pause" ? "Paused" : "Cancelled"}{" "}
          <strong>{selected.size}</strong> recurring rule
          {selected.size === 1 ? "" : "s"}.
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
        <p className="text-[13.5px]">Audit cancelled — no changes saved.</p>
      </div>
    );
  }

  const onSave = () => {
    if (selected.size === 0) return;
    void confirmProposal(proposal.proposalId, {
      recurring_ids: Array.from(selected),
    });
  };

  const actionVerb = action === "pause" ? "Pause" : "Cancel";

  return (
    <div className="ui-panel overflow-hidden">
      <div className="ui-panel-header">
        <div className="flex min-w-0 items-center gap-2">
          <span
            className="material-symbols-outlined text-[18px] text-on-surface-variant"
            aria-hidden
          >
            fact_check
          </span>
          <h3 className="ui-panel-title truncate">
            {actionVerb} {items.length} recurring rule
            {items.length === 1 ? "" : "s"}
          </h3>
        </div>
        <span className="ui-chip shrink-0">Review &amp; save</span>
      </div>

      <ul className="ui-list">
        {items.map((item) => {
          const checked = selected.has(item.id);
          return (
            <li key={item.id} className="ui-row py-2.5">
              <input
                type="checkbox"
                checked={checked}
                onChange={() => toggle(item.id)}
                disabled={disabled}
                aria-label={`${actionVerb} ${item.merchant}`}
                className="size-4 accent-primary"
              />
              <div className="flex-1 min-w-0">
                <p className="truncate text-[14px] font-medium text-on-surface">
                  {item.merchant}
                </p>
                <p className="ui-meta ui-num mt-0.5 truncate">
                  {formatCurrency(Number(item.amount), currency)} ·{" "}
                  every {item.interval} {item.frequency}
                </p>
              </div>
              {!item.is_active ? (
                <span className="ui-chip">
                  Paused
                </span>
              ) : null}
            </li>
          );
        })}
      </ul>

      <footer className="flex items-center justify-between gap-3 border-t border-outline-variant px-4 py-3">
        <p className="ui-meta ui-num truncate">
          {selected.size} of {items.length} selected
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
            disabled={disabled || selected.size === 0}
            className="ui-btn ui-btn-primary ui-btn-sm"
          >
            {proposal.status === "committing"
              ? "Saving…"
              : `${actionVerb} ${selected.size}`}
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
