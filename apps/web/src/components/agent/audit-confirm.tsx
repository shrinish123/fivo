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
      <div className="flex items-center gap-2 px-4 py-3 rounded-xl border border-outline-variant bg-tertiary-container/40 text-on-tertiary-container">
        <span className="material-symbols-outlined text-base" aria-hidden>
          check_circle
        </span>
        <p className="text-body-small">
          {action === "pause" ? "Paused" : "Cancelled"}{" "}
          <strong>{selected.size}</strong> recurring rule
          {selected.size === 1 ? "" : "s"}.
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
        <p className="text-body-small">Audit cancelled — no changes saved.</p>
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
    <div className="rounded-2xl border border-outline-variant bg-surface-container overflow-hidden">
      <header className="px-4 pt-3 pb-2 flex items-center gap-2">
        <span
          className="material-symbols-outlined text-base text-primary"
          aria-hidden
        >
          fact_check
        </span>
        <h3 className="text-title-small font-medium flex-1 truncate">
          {actionVerb} {items.length} recurring rule
          {items.length === 1 ? "" : "s"}
        </h3>
        <span className="text-label-small text-on-surface-variant">
          Review &amp; save
        </span>
      </header>

      <ul className="px-4 pb-2 divide-y divide-outline-variant/40">
        {items.map((item) => {
          const checked = selected.has(item.id);
          return (
            <li
              key={item.id}
              className="py-2 flex items-center gap-3"
            >
              <input
                type="checkbox"
                checked={checked}
                onChange={() => toggle(item.id)}
                disabled={disabled}
                aria-label={`${actionVerb} ${item.merchant}`}
                className="size-4 accent-primary"
              />
              <div className="flex-1 min-w-0">
                <p className="text-body-medium text-on-surface truncate">
                  {item.merchant}
                </p>
                <p className="text-label-small text-on-surface-variant">
                  {formatCurrency(Number(item.amount), currency)} ·{" "}
                  every {item.interval} {item.frequency}
                </p>
              </div>
              {!item.is_active ? (
                <span className="text-label-small px-1.5 py-0.5 rounded-full bg-surface-container-high text-on-surface-variant">
                  Paused
                </span>
              ) : null}
            </li>
          );
        })}
      </ul>

      <footer className="px-4 py-3 flex items-center justify-between border-t border-outline-variant bg-surface-container-low">
        <p className="text-label-small text-on-surface-variant">
          {selected.size} of {items.length} selected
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
            disabled={disabled || selected.size === 0}
            className="text-body-small px-4 py-1.5 rounded-full bg-primary text-on-primary disabled:opacity-40"
          >
            {proposal.status === "committing"
              ? "Saving…"
              : `${actionVerb} ${selected.size}`}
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
