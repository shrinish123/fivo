import { monthRange, todayInZone } from "./dates";

const ICON_BY_KEYWORD: Record<string, string> = {
  income: "payments",
  groceries: "shopping_bag",
  housing: "home",
  utilities: "bolt",
  food: "restaurant",
  dining: "restaurant",
  transport: "directions_car",
  shopping: "shopping_bag",
  entertainment: "movie",
  subscriptions: "subscriptions",
  health: "favorite",
  education: "school",
  travel: "flight",
  savings: "savings",
  investments: "trending_up",
  gifts: "redeem",
};

export function pickIcon(
  categoryName: string | null | undefined,
  type: string,
): string {
  if (type === "income") return "payments";
  const key = categoryName?.toLowerCase() ?? "";
  for (const k of Object.keys(ICON_BY_KEYWORD)) {
    if (key.includes(k)) return ICON_BY_KEYWORD[k];
  }
  return "receipt_long";
}

// Force "en-US" so USD renders as "$0.00" (not the locale-dependent "US$0.00")
// while non-USD currencies still produce their native symbol (e.g. "₹", "€").
export function formatCurrency(amount: number, currency: string): string {
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(amount);
  } catch {
    return `${currency} ${amount.toFixed(2)}`;
  }
}

export function relativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  const now = Date.now();
  const diffH = Math.round((now - then) / 3_600_000);
  if (diffH < 1) return "Just now";
  if (diffH < 24) return `${diffH} ${diffH === 1 ? "hour" : "hours"} ago`;
  const diffD = Math.round(diffH / 24);
  if (diffD === 1) return "Yesterday";
  if (diffD < 7) return `${diffD} days ago`;
  return new Date(iso).toLocaleDateString();
}

/** "02:30 PM" — short clock for the meta line. */
export function formatTime(iso: string, timeZone?: string): string {
  try {
    return new Date(iso).toLocaleTimeString(undefined, {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: timeZone || undefined,
    });
  } catch {
    return "";
  }
}

/** The exact moment, for tooltips: "Wed, May 28, 2026, 2:30 PM", on the
 *  clock of `timeZone` (an IANA name, the user's from their profile) or,
 *  when unset, the browser's. No zone name after it: the time is already
 *  the user's own, and most browsers would write it as "GMT+5:30". */
export function formatExact(iso: string, timeZone?: string): string {
  const show = (zone?: string) =>
    new Date(iso).toLocaleString(undefined, {
      weekday: "short",
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
      timeZone: zone,
    });
  try {
    return show(timeZone || undefined);
  } catch {
    // A timezone name this browser doesn't know: the device's clock is
    // the closest thing to the user's (as lib/dates does).
    return show();
  }
}

/** Pretty single-line summary of how a txn is distributed, for tooltips.
 *  e.g. "1,000 INR/month across May – Jul 2026 (3 months)". Accepts the
 *  loosely-typed distribution payload — passed through any/Record because
 *  this is shared across pages that import lightly. */
export function describeDistribution(
  dist: {
    months: number;
    start_month: string;
    end_month: string;
    allocations: { amount: number }[];
  },
  currency: string,
): string {
  const monthFmt = (iso: string) =>
    new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, {
      month: "short",
      year: "numeric",
      timeZone: "UTC",
    });
  const first = dist.allocations[0]?.amount ?? 0;
  return `${formatCurrency(first, currency)}/mo across ${monthFmt(
    dist.start_month,
  )} – ${monthFmt(dist.end_month)} (${dist.months} months)`;
}

/** The first and last day of the month the user is in now. */
export function currentMonthRange(timeZone?: string): { start: string; end: string } {
  return monthRange(todayInZone(timeZone));
}
