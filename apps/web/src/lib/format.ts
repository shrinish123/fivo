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

export function currentMonthRange(): { start: string; end: string } {
  const d = new Date();
  const start = new Date(d.getFullYear(), d.getMonth(), 1)
    .toISOString()
    .slice(0, 10);
  const end = new Date(d.getFullYear(), d.getMonth() + 1, 0)
    .toISOString()
    .slice(0, 10);
  return { start, end };
}
