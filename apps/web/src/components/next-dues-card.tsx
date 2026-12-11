"use client";

import { ApiError, listLoans, payLoan, type LoanResponse } from "@fivo/api";
import Link from "next/link";
import { useEffect, useState } from "react";

import { useUser } from "@/components/user-provider";
import { formatCurrency } from "@/lib/format";

/** "2026-11-07" → "7 Nov". */
export function shortDate(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
  });
}

/** "Overdue 2 days", "Due today", "Due tomorrow", "Due 7 Nov". */
export function dueLabel(loan: LoanResponse): string {
  const d = loan.days_until_due;
  if (loan.status === "closed") return "Paid off";
  if (d < 0) return `Overdue ${-d} day${d === -1 ? "" : "s"}`;
  if (d === 0) return "Due today";
  if (d === 1) return "Due tomorrow";
  if (d <= 3) return `Due in ${d} days`;
  return `Due ${shortDate(loan.next_due_date)}`;
}

export function DueChip({ loan }: { loan: LoanResponse }) {
  const tone =
    loan.status === "overdue"
      ? "!border-error/40 !text-error"
      : loan.status === "due_today" || loan.status === "due_soon"
        ? "!border-primary/40 !text-primary"
        : "";
  return (
    <span data-testid="loan-due" data-status={loan.status} className={`ui-chip ${tone}`}>
      {dueLabel(loan)}
    </span>
  );
}

/** Overdue or due soon: what this card lists. */
const isClose = (l: LoanResponse) => l.is_active && l.status !== "upcoming";

/**
 * Overdue and due-within-3-days EMIs and card bills, with "Mark paid".
 * Renders nothing when nothing is close.
 */
export function NextDuesCard({ refreshKey = 0 }: { refreshKey?: number }) {
  const { user } = useUser();
  const currency = user?.preferred_currency ?? "INR";
  const [dues, setDues] = useState<LoanResponse[] | null>(null);
  const [bump, setBump] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    listLoans()
      .then((all) => alive && setDues(all.filter(isClose)))
      // A refresh that fails keeps the dues that were showing.
      .catch(() => alive && setDues((shown) => shown));
    return () => {
      alive = false;
    };
  }, [refreshKey, bump]);

  if (!dues || dues.length === 0) return null;

  async function pay(loan: LoanResponse) {
    setError(null);
    try {
      const paid = await payLoan(loan.id);
      // Show the payment at once, from the server's answer: if the re-read
      // below fails, the row must not stay up with a live "Paid" button
      // (a second click would pay the next instalment).
      setDues((shown) => shown?.map((l) => (l.id === paid.id ? paid : l)).filter(isClose) ?? shown);
      setBump((n) => n + 1);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't mark it paid");
    }
  }

  return (
    <section data-testid="next-dues" className="ui-panel">
      <div className="ui-panel-header">
        <h2 className="ui-panel-title">Dues</h2>
        <Link href="/app/loans" className="ui-btn ui-btn-ghost ui-btn-sm">
          All loans
        </Link>
      </div>
      <ul className="ui-list">
        {dues.slice(0, 3).map((loan) => (
          <li key={loan.id} className="ui-row">
            <span className="material-symbols-outlined text-[18px] text-on-surface-variant" aria-hidden>
              {loan.kind === "credit_card" ? "credit_card" : "account_balance"}
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-[14px] font-medium text-on-surface">{loan.name}</p>
              <DueChip loan={loan} />
            </div>
            <p className="ui-num text-[14px] font-medium text-on-surface">
              {formatCurrency(loan.amount_due, currency)}
            </p>
            <button
              type="button"
              onClick={() => pay(loan)}
              data-testid="next-dues-pay"
              className="ui-btn ui-btn-secondary ui-btn-sm"
            >
              Paid
            </button>
          </li>
        ))}
      </ul>
      {error && <p className="px-4 pb-3 text-[13px] text-error">{error}</p>}
    </section>
  );
}
