"use client";

import {
  getDailySpend,
  getStreak,
  listTransactions,
  listVoiceCalls,
  type StreakResponse,
  type TransactionResponse,
} from "@fivo/api";
import { useEffect, useRef, useState } from "react";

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
// Spends logged on the call are named under the strip; past this many, a count.
const MAX_NAMED = 4;
// How long after the set time Fivo still rings (the scheduler's DIAL_WINDOW).
const DIAL_WINDOW = 120;
// A call that is being placed or is on the line.
const LIVE = new Set(["pending", "dialing", "initiated", "queued", "ringing", "in-progress", "call-disconnected"]);
// Spend labels: 12px type is about this wide per character, up to a cap.
const LABEL_CHAR = 6.6;
const LABEL_MAX = 168;
const LABEL_GAP = 10;

/** Tonight's call, as the strip shows it. */
type Call =
  | { kind: "settled"; at: number; logged: number }
  // A call is coming (or hasn't happened yet) today.
  | { kind: "due"; at: number }
  // Being placed, ringing, or on the line right now.
  | { kind: "calling"; at: number }
  // Fivo rang today and the call didn't go through.
  | { kind: "missed"; at: number }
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
        // What "Spent today" above counts: completed expenses only.
        status: "completed",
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
    .filter(
      (t) =>
        t.transaction_type === "expense" &&
        dateInZone(t.occurred_at, tz) === today &&
        // A purchase spread over months counts today only by its share, so
        // its full amount doesn't belong beside "Spent today".
        !t.distribution,
    );

  // Today's daily calls, newest first as the API lists them.
  const dailies = (calls.data ?? []).filter((c) => c.kind === "daily" && c.call_date === today);
  const settled = dailies.find((c) => c.status === "completed");
  const live = dailies.find((c) => LIVE.has(c.status));
  // One Fivo placed (not "Call me now" or a browser call) that ended unanswered.
  const rang = dailies.find((c) => c.trigger === "scheduled" || c.trigger === "retry");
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
  } else if (live) {
    call = { kind: "calling", at: minutesInZone(live.created_at, tz) };
  } else if (user?.is_demo) {
    call = { kind: "demo", at: callAt };
  } else if (rang) {
    call = { kind: "missed", at: minutesInZone(rang.created_at, tz) };
  } else if (user?.daily_call_enabled && callDay) {
    call = { kind: "due", at: callAt };
  }

  // A spend said on the call is saved with the moment it was said, not when
  // the money went. Those have no time of day of their own: they are named
  // under the strip instead of piled under the call's node.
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
        onCall={todays.filter((t) => onCall.has(t.id))}
        call={call}
        tz={tz}
        whole={whole}
      />
    </section>
  );
}

function TonightStrip({
  spends,
  onCall,
  call,
  tz,
  whole,
}: {
  /** Spends with a time of day. */
  spends: TransactionResponse[];
  /** Spends logged on the call: named under the strip. */
  onCall: TransactionResponse[];
  call: Call;
  tz: string | undefined;
  whole: (n: number) => string;
}) {
  const [hover, setHover] = useState<string | null>(null);
  // The strip's width, to keep labels inside it and off each other. Until
  // it is measured (and where it can't be), a middling guess.
  const strip = useRef<HTMLDivElement>(null);
  const [measured, setMeasured] = useState(0);
  useEffect(() => {
    const el = strip.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => setMeasured(el.clientWidth));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  const width = measured || 640;

  const now = minutesInZone(new Date(), tz);
  const node = call.kind === "none" ? null : call.at;
  const times = spends.map((s) => minutesInZone(new Date(s.occurred_at), tz));
  const marks = node == null ? times : [node, ...times];
  const start = Math.floor(Math.min(DAY_START, ...marks) / 60) * 60;
  const end = Math.ceil(Math.max(DAY_END, ...marks) / 60) * 60;
  const share = (m: number) => (Math.min(Math.max(m, start), end) - start) / (end - start);
  const at = (m: number) => `${share(m) * 100}%`;
  const max = Math.max(1, ...spends.map((s) => s.amount));
  const sizeOf = (s: TransactionResponse) => 8 + 14 * Math.sqrt(s.amount / max);

  // Where a spend's label sits: centred on its dot, pushed in from the
  // strip's ends so it isn't cut off. `shift` is how far it was pushed.
  const labelOf = (s: TransactionResponse, x: number) => {
    const w = Math.min(LABEL_MAX, `${s.merchant_name} ${whole(s.amount)}`.length * LABEL_CHAR);
    const centre = Math.min(Math.max(x * width, w / 2), Math.max(width - w / 2, w / 2));
    return { from: centre - w / 2, to: centre + w / 2, shift: centre - x * width };
  };
  // Labels for the biggest three, skipping any that would run into a
  // bigger one's.
  const labelled = new Set<string>();
  const taken: { from: number; to: number }[] = [];
  [...spends]
    .map((s, i) => ({ s, x: share(times[i]) }))
    .sort((a, b) => b.s.amount - a.s.amount)
    .forEach(({ s, x }) => {
      const span = labelOf(s, x);
      if (labelled.size < 3 && taken.every((t) => span.from > t.to + LABEL_GAP || span.to < t.from - LABEL_GAP)) {
        labelled.add(s.id);
        taken.push(span);
      }
    });
  // "now" and the end labels give way to the call's label.
  const clearOfNode = (m: number, by: number) => node == null || Math.abs(share(m) - share(node)) > by;

  // Fivo keeps ringing for a while after the set time; past that, no call is coming.
  const waiting = call.kind === "due" && now < call.at + DIAL_WINDOW;
  const status =
    call.kind === "settled"
      ? `Settled at ${clock(call.at)} · ${call.logged} logged on the call`
      : call.kind === "calling"
        ? "Fivo is calling now"
        : call.kind === "missed"
          ? "Missed tonight's call"
          : call.kind === "due"
            ? now < call.at
              ? `Fivo calls at ${clock(call.at)}`
              : waiting
                ? "Tonight's call hasn't happened yet"
                : "Tonight's call didn't happen"
            : call.kind === "demo"
              ? `Fivo would call at ${clock(call.at)} · off in the demo`
              : "No call today";

  return (
    <div className="mt-6 border-t border-outline-variant/70 px-5 pb-5 pt-4">
      <div className="mb-3 flex items-baseline justify-between gap-4">
        <p className="text-[13px] font-medium text-on-surface">Tonight</p>
        <p className="text-right text-[13px] text-on-surface-variant" data-testid="tonight-status">
          {status}
        </p>
      </div>

      {/* Not an image: the spends on it are buttons, each with its own name. */}
      {spends.length > 0 && (
        <p className="sr-only" data-testid="tonight-summary">
          {spends.length} {spends.length === 1 ? "spend" : "spends"} today, by time of day.
        </p>
      )}
      <div ref={strip} className="relative h-[92px]">
        {/* The day's line, morning to night; up to now, it's done. */}
        <div className="absolute inset-x-0 top-[52px] h-px bg-outline-variant" />
        <div
          className="absolute left-0 top-[51px] h-[3px] rounded-full"
          style={{ width: at(Math.min(now, end)), background: "color-mix(in srgb, var(--color-on-surface) 35%, transparent)" }}
        />

        {/* Spends at their time of day, sized by amount. */}
        {spends.map((s, i) => {
          const size = sizeOf(s);
          return (
            <div key={s.id} className="absolute top-[52px]" style={{ left: at(times[i]) }} data-testid="tonight-spend">
              <button
                type="button"
                aria-label={`${s.merchant_name} ${whole(s.amount)} at ${clock(times[i])}`}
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
              {(labelled.has(s.id) || hover === s.id) && (
                <span
                  data-testid="tonight-label"
                  className="absolute overflow-hidden text-ellipsis whitespace-nowrap text-[12px] text-on-surface-variant"
                  style={{
                    maxWidth: LABEL_MAX,
                    transform: `translate(calc(-50% + ${Math.round(labelOf(s, share(times[i])).shift)}px), -38px)`,
                  }}
                >
                  {s.merchant_name} <span className="text-on-surface">{whole(s.amount)}</span>
                </span>
              )}
            </div>
          );
        })}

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
            <span
              className={`absolute grid size-8 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full ${
                waiting || call.kind === "calling" ? "voice-pulse" : ""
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

      {/* What was said on the call: named here, not placed on the day's
          line, since their saved time is the call's. */}
      {onCall.length > 0 && (
        <p className="mt-3 text-[12px] text-on-surface-variant" data-testid="tonight-on-call">
          Logged on the call:{" "}
          {onCall.slice(0, MAX_NAMED).map((s, i) => (
            <span key={s.id}>
              {i > 0 && ", "}
              {s.merchant_name} <span className="text-on-surface">{whole(s.amount)}</span>
            </span>
          ))}
          {onCall.length > MAX_NAMED && ` and ${onCall.length - MAX_NAMED} more`}
        </p>
      )}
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
