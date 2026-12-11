"use client";

import {
  getDailySpend,
  getStreak,
  listTransactions,
  listVoiceCalls,
  type StreakResponse,
  type TransactionResponse,
} from "@fivo/api";
import { useState } from "react";

import { useUser } from "@/components/user-provider";
import { useApi } from "@/hooks/use-api";
import { dateInZone, minutesInZone, todayInZone } from "@/lib/dates";
import { formatCurrency } from "@/lib/format";

/**
 * Home's hero: today, read as a day that the evening call settles.
 * The day's spend in large type, what's left per day, the streak,
 * and the Tonight strip: today's spends dropped at their time of day,
 * ending in the call. Before the call its node rings; after, it says
 * when the call settled the day.
 */

// The strip runs 6 am to 11 pm, stretched to fit a spend or a call outside
// those hours (a chai after midnight), in whole hours.
const DAY_START = 6 * 60;
const DAY_END = 23 * 60;
// Where the call sits when no time is saved: the time new accounts start on.
const DEFAULT_CALL = 20 * 60 + 30;
const EVERY_DAY = 127;
// Spends logged on the call sit beside its node; past this many, a count.
const MAX_BESIDE = 5;

/** Tonight's call, as the strip shows it. */
type Call =
  | { kind: "settled"; at: number; logged: number }
  // A call is coming (or hasn't happened yet) today.
  | { kind: "due"; at: number }
  // The demo has no phone calls: the node shows where one would be.
  | { kind: "demo"; at: number }
  // Calls are off, or today isn't a call day.
  | { kind: "none" };

type StreakDay = StreakResponse["days"][number]["status"];

// Shape as well as colour: on Ember's and Fresh's card "logged" and
// "today" would otherwise be the same dot.
const STREAK_DOT: Record<StreakDay, React.CSSProperties> = {
  done: { background: "var(--color-budget-ok)" },
  today: { boxShadow: "inset 0 0 0 1.5px var(--color-voice)" },
  missed: { boxShadow: "inset 0 0 0 1px var(--color-outline-variant)" },
  off: { boxShadow: "inset 0 0 0 1px var(--color-outline-variant)", opacity: 0.5 },
  before: { background: "var(--color-surface-container-highest)", opacity: 0.5 },
};

export function TodayCard({ refreshKey }: { refreshKey: number }) {
  const { user } = useUser();
  const tz = user?.timezone || undefined;
  const today = todayInZone(tz);
  // Settings → Streak. Off: no request, nothing shown.
  const streaksOn = user ? (user.streaks_enabled ?? true) : false;

  const daily = useApi(() => getDailySpend(), [refreshKey]);
  // Today's expenses by date. (Not a slice of the recent list: income, a
  // busy day or future-dated entries would push some of today's out of it.)
  const listed = useApi(
    () =>
      listTransactions({
        date_from: today,
        date_to: today,
        transaction_type: "expense",
        per_page: 100,
        group_by: "date",
      }),
    [refreshKey, today],
  );
  const streak = useApi(() => (streaksOn ? getStreak() : Promise.resolve(null)), [refreshKey, streaksOn]);
  const calls = useApi(() => listVoiceCalls(), [refreshKey]);

  const data = daily.data;
  const currency = data?.currency ?? user?.preferred_currency ?? "INR";
  const whole = (n: number) => formatCurrency(Math.round(n), currency).replace(/\.00$/, "");

  if (daily.loading && !data) {
    return (
      <section className="ui-panel hero-card mb-6 p-5">
        <div className="h-36 animate-pulse rounded bg-surface-container-high" />
      </section>
    );
  }
  // Only with nothing to show: a refresh that fails keeps the last figures.
  if (!data) {
    return (
      <section data-testid="today-card" className="ui-panel hero-card mb-6 p-5">
        <p role="alert" className="text-[13px] text-on-surface">
          {daily.error ?? "Couldn't load today."}
        </p>
      </section>
    );
  }

  const days = data.spend.length;
  const todayIdx = data.today ? Number(data.today.slice(8, 10)) - 1 : days - 1;
  const spentToday = data.spend[todayIdx] ?? 0;
  const spentMonth = data.spend.reduce((a, v) => a + v, 0);
  const daysLeft = days - todayIdx;
  const perDay = data.budget != null ? Math.max(0, data.budget - spentMonth) / daysLeft : null;

  const todays = (listed.data?.groups ?? [])
    .flatMap((g) => g.transactions)
    .filter((t) => t.transaction_type === "expense" && dateInZone(t.occurred_at, tz) === today);

  const settled = (calls.data ?? []).find(
    (c) => c.kind === "daily" && c.call_date === today && c.status === "completed",
  );
  const callAt = minutesOf(user?.daily_call_time) ?? DEFAULT_CALL;
  const callDay = ((user?.daily_call_days ?? EVERY_DAY) >> weekdayOf(today)) & 1;
  let call: Call = { kind: "none" };
  if (settled) {
    const started = new Date(settled.created_at).getTime();
    call = {
      kind: "settled",
      at: minutesInZone(new Date(started + (settled.duration_seconds ?? 0) * 1000), tz),
      logged: settled.expense_count ?? 0,
    };
  } else if (user?.is_demo) {
    call = { kind: "demo", at: callAt };
  } else if (user?.daily_call_enabled && callDay) {
    call = { kind: "due", at: callAt };
  }

  // A spend said on the call is saved with the moment it was said, not when
  // the money went. Those have no time of day of their own: they sit beside
  // the call's node instead of in a pile under it.
  const onCall = new Set<string>();
  if (settled) {
    const from = new Date(settled.created_at).getTime() - 60_000;
    const to = from + ((settled.duration_seconds ?? 0) + 600) * 1000;
    for (const t of todays) {
      const at = new Date(t.occurred_at).getTime();
      if (t.voice_call_id === settled.id && at >= from && at <= to) onCall.add(t.id);
    }
  }

  return (
    <section data-testid="today-card" className="ui-panel hero-card mb-6 overflow-hidden">
      <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-4 px-5 pt-5">
        <div>
          <p className="text-[13px] text-on-surface-variant">Spent today</p>
          <p data-testid="today-spent" className="figure-num mt-1 text-[56px] leading-[0.95] text-on-surface">
            {whole(spentToday)}
          </p>
          {perDay != null && (
            <p className="mt-2 text-[17px] text-on-surface">
              {whole(perDay)} a day left for the next {daysLeft} {daysLeft === 1 ? "day" : "days"}
            </p>
          )}
        </div>
        {streak.data && (
          <div className="pb-1 sm:text-right" data-testid="today-streak">
            <p className="figure-num text-[28px] leading-none text-on-surface">{streak.data.current}</p>
            <p className="mt-1 text-[13px] text-on-surface-variant">
              {streak.data.current === 1 ? "day" : "days"} logged in a row
            </p>
            <div className="mt-2 flex gap-1 sm:justify-end" aria-hidden>
              {streak.data.days.slice(-7).map((d) => (
                <span
                  key={d.date}
                  data-status={d.status}
                  className="size-2 rounded-full"
                  style={STREAK_DOT[d.status]}
                />
              ))}
            </div>
          </div>
        )}
      </div>

      <TonightStrip
        spends={todays.filter((t) => !onCall.has(t.id))}
        beside={todays.filter((t) => onCall.has(t.id))}
        call={call}
        tz={tz}
        whole={whole}
      />
    </section>
  );
}

function TonightStrip({
  spends,
  beside,
  call,
  tz,
  whole,
}: {
  /** Spends with a time of day. */
  spends: TransactionResponse[];
  /** Spends logged on the call: drawn beside its node. */
  beside: TransactionResponse[];
  call: Call;
  tz: string | undefined;
  whole: (n: number) => string;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const now = minutesInZone(new Date(), tz);
  const node = call.kind === "none" ? null : call.at;
  const times = spends.map((s) => minutesInZone(new Date(s.occurred_at), tz));
  const marks = node == null ? times : [node, ...times];
  const start = Math.floor(Math.min(DAY_START, ...marks) / 60) * 60;
  const end = Math.ceil(Math.max(DAY_END, ...marks) / 60) * 60;
  const share = (m: number) => (Math.min(Math.max(m, start), end) - start) / (end - start);
  const at = (m: number) => `${share(m) * 100}%`;
  const all = [...spends, ...beside];
  const max = Math.max(1, ...all.map((s) => s.amount));
  const sizeOf = (s: TransactionResponse) => 8 + 14 * Math.sqrt(s.amount / max);
  // Labels for the biggest three, skipping any that would sit on top of
  // a bigger one's (within 9% of the strip).
  const labelled = new Set<string>();
  const placed: number[] = [];
  [...spends]
    .map((s, i) => ({ s, x: share(times[i]) }))
    .sort((a, b) => b.s.amount - a.s.amount)
    .forEach(({ s, x }) => {
      if (labelled.size < 3 && placed.every((p) => Math.abs(p - x) > 0.09)) {
        labelled.add(s.id);
        placed.push(x);
      }
    });
  // "now" and the end labels give way to the call's label.
  const clearOfNode = (m: number, by: number) => node == null || Math.abs(share(m) - share(node)) > by;

  const status =
    call.kind === "settled"
      ? `Settled at ${clock(call.at)} · ${call.logged} logged on the call`
      : call.kind === "due"
        ? now < call.at
          ? `Fivo calls at ${clock(call.at)}`
          : "Tonight's call hasn't happened yet"
        : call.kind === "demo"
          ? `Fivo would call at ${clock(call.at)} · off in the demo`
          : "No call today";

  const dot = (s: TransactionResponse, label: string, size: number) => (
    <button
      type="button"
      aria-label={label}
      onMouseEnter={() => setHover(s.id)}
      onMouseLeave={() => setHover(null)}
      onFocus={() => setHover(s.id)}
      onBlur={() => setHover(null)}
      className="absolute -translate-x-1/2 -translate-y-1/2 rounded-full"
      style={{
        width: size,
        height: size,
        background: "var(--color-on-surface)",
        boxShadow: "0 0 0 2px var(--color-surface-container)",
      }}
    />
  );
  const name = (s: TransactionResponse) => (
    <span className="absolute -translate-x-1/2 -translate-y-[38px] whitespace-nowrap text-[12px] text-on-surface-variant">
      {s.merchant_name} <span className="text-on-surface">{whole(s.amount)}</span>
    </span>
  );

  return (
    <div className="mt-6 border-t border-outline-variant/70 px-5 pb-5 pt-4">
      <div className="mb-3 flex items-baseline justify-between gap-4">
        <p className="text-[13px] font-medium text-on-surface">Tonight</p>
        <p className="text-right text-[13px] text-on-surface-variant" data-testid="tonight-status">
          {status}
        </p>
      </div>

      {/* Not an image: the spends on it are buttons, each with its own name. */}
      <p className="sr-only" data-testid="tonight-summary">
        {all.length} {all.length === 1 ? "spend" : "spends"} today, by time of day.
      </p>
      <div className="relative h-[92px]">
        {/* The day's line, morning to night; up to now, it's done. */}
        <div className="absolute inset-x-0 top-[52px] h-px bg-outline-variant" />
        <div
          className="absolute left-0 top-[51px] h-[3px] rounded-full"
          style={{ width: at(Math.min(now, end)), background: "color-mix(in srgb, var(--color-on-surface) 35%, transparent)" }}
        />

        {/* Spends at their time of day, sized by amount. */}
        {spends.map((s, i) => (
          <div key={s.id} className="absolute top-[52px]" style={{ left: at(times[i]) }} data-testid="tonight-spend">
            {dot(s, `${s.merchant_name} ${whole(s.amount)} at ${clock(times[i])}`, sizeOf(s))}
            {(labelled.has(s.id) || hover === s.id) && name(s)}
          </div>
        ))}

        {/* Now. */}
        {now > start && now < end && (
          <div className="absolute top-[34px] h-9 w-px bg-on-surface-variant/60" style={{ left: at(now) }}>
            {share(now) > 0.1 && share(now) < 0.9 && clearOfNode(now, 0.1) && (
              <span className="absolute left-1/2 top-[40px] -translate-x-1/2 text-[11px] text-on-surface-muted">now</span>
            )}
          </div>
        )}

        {/* The evening call: the day's end. */}
        {call.kind !== "none" && (
          <div className="absolute top-[52px]" style={{ left: at(call.at) }} data-testid="tonight-call" data-call={call.kind}>
            {/* What was said on the call, in a row leading up to it. */}
            {beside.slice(0, MAX_BESIDE).map((s, i) => (
              <div key={s.id} className="absolute" style={{ left: -(30 + i * 18) }} data-testid="tonight-spend-on-call">
                {dot(s, `${s.merchant_name} ${whole(s.amount)}, logged on the call`, Math.min(sizeOf(s), 14))}
                {hover === s.id && name(s)}
              </div>
            ))}
            {beside.length > MAX_BESIDE && (
              <span
                className="absolute -translate-x-full -translate-y-1/2 whitespace-nowrap text-[11px] text-on-surface-muted"
                style={{ left: -(22 + MAX_BESIDE * 18) }}
              >
                +{beside.length - MAX_BESIDE}
              </span>
            )}
            <span
              className={`absolute grid size-8 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full ${
                call.kind === "due" ? "voice-pulse" : ""
              }`}
              style={{
                background: call.kind === "settled" ? "var(--color-budget-ok)" : "var(--color-voice)",
                color: "var(--color-on-voice)",
              }}
              aria-hidden
            >
              {/* A tick once settled: on some cards the two colours are the same. */}
              {call.kind === "settled" ? (
                <span className="material-symbols-outlined text-[18px]">check</span>
              ) : (
                <VoiceBars />
              )}
            </span>
            <span className="absolute -translate-x-1/2 translate-y-[22px] whitespace-nowrap text-[12px] text-on-surface-variant">
              {clock(call.at)}
            </span>
          </div>
        )}

        {/* The ends, unless the call's or now's label would sit on them. */}
        {(node == null || share(node) > 0.12) && share(now) > 0.1 && (
          <span className="absolute left-0 top-[72px] text-[11px] text-on-surface-muted">{clock(start)}</span>
        )}
        {(node == null || share(node) < 0.82) && (
          <span className="absolute right-0 top-[72px] text-[11px] text-on-surface-muted">{clock(end)}</span>
        )}
      </div>
    </div>
  );
}

/** Fivo's five drawn bars (the logo's voice mark), in the current colour. */
export function VoiceBars() {
  return (
    <span className="voice-bars" aria-hidden>
      {[40, 75, 100, 70, 45].map((h, i) => (
        <span key={i} style={{ height: `${h}%` }} />
      ))}
    </span>
  );
}

function minutesOf(hhmm: string | null | undefined): number | null {
  if (!hhmm) return null;
  const [h, m] = hhmm.split(":").map(Number);
  return Number.isFinite(h) ? h * 60 + (m || 0) : null;
}

/** A calendar date's weekday, Monday first (0), as daily_call_days counts. */
function weekdayOf(date: string): number {
  const [y, m, d] = date.split("-").map(Number);
  return (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
}

function clock(minutes: number): string {
  const h = Math.floor(minutes / 60) % 24;
  const m = minutes % 60;
  const suffix = h < 12 ? "am" : "pm";
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return m ? `${h12}:${String(m).padStart(2, "0")} ${suffix}` : `${h12} ${suffix}`;
}
