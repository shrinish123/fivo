import type { LoanResponse } from "@fivo/api";

/** "2026-11-07" → "7 Nov". */
export function shortDate(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
  });
}

/** "Overdue 2 days", "Due today", "Due tomorrow", "Due 7 Nov" — as on web. */
export function dueLabel(loan: LoanResponse): string {
  const d = loan.days_until_due;
  if (loan.status === "closed") return "Paid off";
  if (d < 0) return `Overdue ${-d} day${d === -1 ? "" : "s"}`;
  if (d === 0) return "Due today";
  if (d === 1) return "Due tomorrow";
  if (d <= 3) return `Due in ${d} days`;
  return `Due ${shortDate(loan.next_due_date)}`;
}

export function formatLoanAmount(amount: number, currency: string): string {
  try {
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency,
      maximumFractionDigits: 0,
    }).format(amount);
  } catch {
    return `${currency} ${Math.round(amount)}`;
  }
}
