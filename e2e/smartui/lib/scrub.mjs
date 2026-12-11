// Fixtures are committed to a public repo: nothing in them may identify a
// person or sign anyone in. Demo data is made up to begin with; this makes
// sure of the parts that could look real.
const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
const JWT = /eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}/g;
const PHONE = /\+?\d[\d\s-]{8,14}\d/g;

export function scrub(value, key = "") {
  if (Array.isArray(value)) return value.map((v) => scrub(v, key));
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, scrub(v, k)]));
  }
  if (typeof value !== "string") return value;
  let text = value.replace(JWT, "scrubbed-token").replace(EMAIL, "guest@example.com");
  if (/phone|mobile|msisdn|whatsapp/i.test(key)) text = text.replace(PHONE, "+910000000000");
  if (/token|secret|password|api_key/i.test(key)) text = "scrubbed";
  return text;
}

/**
 * The demo account puts today's spends at their times of day, except the ones
 * still ahead when it is made: those it squeezes into the minutes just before.
 * Recorded early in the day, that leaves every spend of today in one clump.
 * The clock the suite runs on is the evening, so give today's spends the day:
 * spread them, in order, between 9 am and 6 pm. Amounts and totals are
 * untouched; only `occurred_at` on today's entries moves.
 */
export function spreadToday(data, { today, offset = "+05:30" }) {
  const local = (iso) => new Date(new Date(iso).getTime() + 5.5 * 3600_000).toISOString().slice(0, 10);
  const times = new Set();
  const walk = (value, visit) => {
    if (Array.isArray(value)) return value.map((v) => walk(v, visit));
    if (value && typeof value === "object") {
      const next = Object.fromEntries(Object.entries(value).map(([k, v]) => [k, walk(v, visit)]));
      return visit(next);
    }
    return value;
  };
  const isToday = (o) => typeof o.occurred_at === "string" && local(o.occurred_at) === today;
  walk(data, (o) => {
    if (isToday(o)) times.add(o.occurred_at);
    return o;
  });
  const order = [...times].sort((a, b) => new Date(a) - new Date(b));
  const start = new Date(`${today}T09:00:00${offset}`).getTime();
  const step = (9 * 3600_000) / (order.length + 1);
  const moved = new Map(order.map((t, i) => [t, new Date(Math.round((start + step * (i + 1)) / 60_000) * 60_000).toISOString().replace(".000Z", "Z")]));
  return walk(data, (o) => (isToday(o) ? { ...o, occurred_at: moved.get(o.occurred_at) } : o));
}
