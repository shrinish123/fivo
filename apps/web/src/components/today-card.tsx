"use client";

import {
  getDailySpend,
  getStreak,
  listTransactions,
  listVoiceCalls,
  type StreakResponse,
  type TransactionResponse,
  type UserResponse,
  type VoiceCallResponse,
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
// Spends logged on a call are named under the strip; past this many, a count.
const MAX_NAMED = 4;
// How long after the set time Fivo still rings (the scheduler's DIAL_WINDOW).
const DIAL_WINDOW = 120;
// A call that is being placed or is on the line.
const LIVE = new Set(["pending", "dialing", "initiated", "queued", "ringing", "in-progress", "call-disconnected"]);
// How often to ask again: while a call is on, and while one is expected.
const POLL_LIVE_MS = 15_000;
const POLL_DUE_MS = 60_000;
// How long an unfinished browser call is watched (the server gives up on
// one the browser never joined after 15 minutes).
const WEB_CALL_WATCH_MS = 20 * 60_000;
// What the scheduler rings again for (RETRY_ON), and the latest it is worth
// looking for that retry.
const RETRYABLE = new Set(["no-answer", "busy", "failed"]);
const RETRY_UNTIL = 23 * 60;
const RETRY_MARGIN = 10;
// After midnight, how many times to ask for the new day before giving up.
const NEW_DAY_TRIES = 5;
// Spend labels: 12px type is about this wide per character, up to a cap.
const LABEL_CHAR = 6.6;
const LABEL_MAX = 168;
const LABEL_GAP = 10;
// Spends closer than this on the strip are one mark (two things said in
// one sentence to the agent are saved in the same minute).
const MERGE_PX = 12;

/** Tonight's call, as the strip shows it. */
type Call =
  | { kind: "settled"; at: number; logged: number }
  // A call is coming (or hasn't happened yet) today.
  | { kind: "due"; at: number }
  // Being placed, ringing, or on the line right now.
  | { kind: "calling"; at: number }
  // Fivo rang today and the call didn't go through. `retryBy`: until when
  // Fivo may still ring again, if it will.
  | { kind: "missed"; at: number; retryBy: number | null }
  // The demo has no phone calls: the node shows where one would be.
  | { kind: "demo"; at: number }
  // Calls are off, or today isn't a call day.
  | { kind: "none" }
  // Today's calls aren't known yet, or couldn't be read: say nothing about one.
  | { kind: "checking" }
  | { kind: "unknown" };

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

/** A call Fivo placed in the evening, as against "Call me now" or a browser call. */
const isEvening = (c: VoiceCallResponse) => c.trigger === "scheduled" || c.trigger === "retry";
const startOf = (c: VoiceCallResponse) => new Date(c.created_at).getTime();

/** What to say about tonight's call, from today's daily calls (newest
 *  first), the user's call settings and the time. */
function tonightsCall(
  dailies: VoiceCallResponse[],
  user: UserResponse | null,
  today: string,
  now: number,
  tz: string | undefined,
): Call {
  // A phone call that is ringing or on the line. Not a browser call: one
  // the browser never joined stays "pending" on the server for a while,
  // and no phone is ringing.
  const live = dailies.find((c) => LIVE.has(c.status) && c.trigger !== "web");
  if (live) return { kind: "calling", at: minutesInZone(live.created_at, tz) };

  const callAt = minutesOf(user?.daily_call_time) ?? DEFAULT_CALL;
  const callDay = ((user?.daily_call_days ?? EVERY_DAY) >> weekdayOf(today)) & 1;
  const expected = !user?.is_demo && !!user?.daily_call_enabled && !!callDay;
  // The evening call is still to come, whatever was said to Fivo earlier
  // in the day ("Call me now", a browser call): the scheduler will ring.
  if (expected && !dailies.some(isEvening) && now < callAt + DIAL_WINDOW) return { kind: "due", at: callAt };

  // Otherwise the newest call that says something about the day: one that
  // finished, or an evening call that didn't go through.
  const last = dailies.find((c) => c.status === "completed" || isEvening(c));
  if (last) {
    return last.status === "completed"
      ? {
          kind: "settled",
          at: minutesInZone(new Date(startOf(last) + (last.duration_seconds ?? 0) * 1000), tz),
          logged: last.expense_count ?? 0,
        }
      : missedCall(last, dailies, user, tz);
  }
  if (user?.is_demo) return { kind: "demo", at: callAt };
  // Expected, never rung, and past the window: it didn't happen.
  if (expected) return { kind: "due", at: callAt };
  return { kind: "none" };
}

/** A missed evening call, and whether Fivo will ring again: only for the
 *  outcomes the scheduler retries, with daily calls and "ring again" on,
 *  within the minutes the user chose, and not once a retry exists. */
function missedCall(
  missed: VoiceCallResponse,
  dailies: VoiceCallResponse[],
  user: UserResponse | null,
  tz: string | undefined,
): Call {
  const at = minutesInZone(missed.created_at, tz);
  const willRetry =
    !!user?.call_retry_enabled &&
    !!user?.daily_call_enabled &&
    RETRYABLE.has(missed.status) &&
    !dailies.some((c) => c.trigger === "retry");
  return {
    kind: "missed",
    at,
    // The scheduler counts the minutes from when the call ended (which can
    // be a few minutes after it started) and ticks once a minute: allow for both.
    retryBy: willRetry ? Math.min(at + (user?.call_retry_minutes ?? 30) + RETRY_MARGIN, RETRY_UNTIL) : null,
  };
}

interface Props {
  refreshKey: number;
  /** Ask the page to re-fetch everything (this card included, through a new
   *  `refreshKey`): a call settled, the tab came back, the day rolled over.
   *  Pass a stable function. */
  onStale?: () => void;
}

export function TodayCard({ refreshKey, onStale }: Props) {
  const { user } = useUser();
  const tz = user?.timezone || undefined;
  // Settings → Streak. Off: no request, nothing shown.
  const streaksOn = user ? (user.streaks_enabled ?? true) : false;

  // The last settled share of spread purchases in "Spent today" (see below),
  // and the day it is for.
  const [spread, setSpread] = useState({ day: "", amount: 0 });

  // The strip is a clock: redraw each minute, and ask for fresh data when
  // the tab comes back into view.
  const [, setMinute] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setMinute((m) => m + 1), 60_000);
    const onVisible = () => {
      if (document.visibilityState !== "visible") return;
      setMinute((m) => m + 1);
      onStale?.();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [onStale]);
  const clockDay = todayInZone(tz);
  const now = minutesInZone(new Date(), tz);

  const daily = useApi(() => getDailySpend(), [refreshKey]);
  // The card is on one day throughout: the server's, once it has answered.
  // If the clock's day is ahead (midnight passed and the new day's figures
  // aren't in yet), the strip stays on the same day as the headline.
  const today = daily.data?.today || clockDay;
  const behind = today !== clockDay;
  // Today's expenses by date. (Not a slice of the recent list: income, a
  // busy day or future-dated entries would push some of today's out of it.)
  // The answer carries the day it was asked for: when the day rolls over,
  // the previous day's list is still in hand for a moment and must not be
  // read as today's.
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
      }).then((list) => ({ day: today, list })),
    [refreshKey, today],
  );
  const streak = useApi(() => (streaksOn ? getStreak() : Promise.resolve(null)), [refreshKey, streaksOn]);
  const calls = useApi(() => listVoiceCalls(), [refreshKey]);

  // Today's daily calls, newest first.
  const dailies = (calls.data ?? [])
    .filter((c) => c.kind === "daily" && c.call_date === today)
    .sort((a, b) => startOf(b) - startOf(a));
  const call: Call = calls.data
    ? tonightsCall(dailies, user, today, now, tz)
    : { kind: calls.error ? "unknown" : "checking" };

  // A browser call that hasn't been reported as finished yet. It isn't
  // "Fivo is calling" (no phone rings, and one the browser never joined
  // stays like this for a while), but it is worth watching for a few
  // minutes: when it does finish, the day settles.
  const browserCallOpen = dailies.some(
    (c) => c.trigger === "web" && LIVE.has(c.status) && Date.now() - startOf(c) < WEB_CALL_WATCH_MS,
  );

  // While a call is on, or one is expected any minute (the evening call,
  // or a retry after a miss), keep asking, so the page settles and shows
  // what was logged without a reload. Not while the tab is hidden.
  const watch =
    call.kind === "calling" || browserCallOpen
      ? POLL_LIVE_MS
      : (call.kind === "due" && now >= call.at - 5 && now < call.at + DIAL_WINDOW) ||
          (call.kind === "missed" && call.retryBy != null && now < call.retryBy)
        ? POLL_DUE_MS
        : 0;
  useEffect(() => {
    if (!watch || !onStale) return;
    const id = setInterval(() => {
      if (document.visibilityState === "visible") onStale();
    }, watch);
    return () => clearInterval(id);
  }, [watch, onStale]);

  // The day rolled over: ask for the new day at once, then each minute for
  // a while in case that request fails (a laptop waking before its network).
  useEffect(() => {
    if (!behind || !onStale) return;
    onStale();
    let tries = 1;
    const id = setInterval(() => {
      if (document.visibilityState !== "visible") return;
      if (++tries > NEW_DAY_TRIES) return clearInterval(id);
      onStale();
    }, POLL_DUE_MS);
    return () => clearInterval(id);
  }, [behind, onStale]);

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

  const list = listed.data?.day === today ? listed.data.list : null;
  const todays = (list?.groups ?? [])
    .flatMap((g) => g.transactions)
    .filter(
      (t) =>
        t.transaction_type === "expense" &&
        dateInZone(t.occurred_at, tz) === today &&
        // A purchase spread over months counts today only by its share, so
        // its full amount doesn't belong beside "Spent today".
        !t.distribution,
    );

  // A spend said on a call is saved with the moment it was said, not when
  // the money went. Those have no time of day of their own: they are named
  // under the strip instead of piled at the call's minutes on the line.
  const windows = dailies
    .filter((c) => c.status === "completed")
    .map((c) => ({ id: c.id, from: startOf(c) - 60_000, to: startOf(c) + ((c.duration_seconds ?? 0) + 600) * 1000 }));
  const saidOnCall = (t: TransactionResponse) => {
    const at = new Date(t.occurred_at).getTime();
    return windows.some((w) => w.id === t.voice_call_id && at >= w.from && at <= w.to);
  };

  // "Spent today" also holds this month's share of purchases spread over
  // months, which the server dates on the 1st. They aren't spends of today,
  // so the strip doesn't draw them: on the 1st, say how much they are,
  // instead of leaving a total with nothing under it.
  //
  // The share is the headline less the listed spends, two separate answers,
  // so it is only worked out when both are fresh and for this day, neither
  // failed, and the list is whole (it stops at 100 rows). Until then the last settled figure
  // stays, as the rest of the card's figures do.
  const drawn = todays.reduce((sum, t) => sum + t.amount, 0);
  const rows = (list?.groups ?? []).reduce((n, g) => n + g.transactions.length, 0);
  const wholeList = !!list && (list.pagination?.total_items ?? rows) <= rows;
  const settled = !!list && !listed.loading && !daily.loading && !listed.error && !daily.error;
  const share = !today.endsWith("-01")
    ? 0
    : !settled
      ? null
      : wholeList
        ? Math.max(0, Math.round(spentToday - drawn))
        : 0;
  if (share !== null && (spread.day !== today || spread.amount !== share)) setSpread({ day: today, amount: share });
  const spreadShare = spread.day === today ? spread.amount : 0;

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
        spends={todays.filter((t) => !saidOnCall(t))}
        onCall={todays.filter(saidOnCall)}
        spreadShare={spreadShare}
        call={call}
        now={now}
        tz={tz}
        whole={whole}
      />
    </section>
  );
}

/** One dot on the strip: a spend, or several too close to tell apart. */
interface Mark {
  id: string;
  items: TransactionResponse[];
  minute: number;
  total: number;
}

function TonightStrip({
  spends,
  onCall,
  spreadShare,
  call,
  now,
  tz,
  whole,
}: {
  /** Spends with a time of day. */
  spends: TransactionResponse[];
  /** Spends logged on a call: named under the strip. */
  onCall: TransactionResponse[];
  /** The part of "Spent today" that is a share of purchases spread over months. */
  spreadShare: number;
  call: Call;
  /** Minutes since midnight, on the user's clock. */
  now: number;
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

  const node = "at" in call ? call.at : null;
  const timed = spends
    .map((s) => ({ s, minute: minutesInZone(s.occurred_at, tz) }))
    .sort((a, b) => a.minute - b.minute);
  const edges = [...timed.map((t) => t.minute), ...(node == null ? [] : [node])];
  const start = Math.floor(Math.min(DAY_START, ...edges) / 60) * 60;
  const end = Math.ceil(Math.max(DAY_END, ...edges) / 60) * 60;
  const share = (m: number) => (Math.min(Math.max(m, start), end) - start) / (end - start);
  const at = (m: number) => `${share(m) * 100}%`;

  // Spends too close to tell apart become one mark, with a count.
  const marks: Mark[] = [];
  for (const { s, minute } of timed) {
    const last = marks[marks.length - 1];
    if (last && (share(minute) - share(last.minute)) * width < MERGE_PX) {
      last.items.push(s);
      last.total += s.amount;
    } else {
      marks.push({ id: s.id, items: [s], minute, total: s.amount });
    }
  }
  const max = Math.max(1, ...marks.map((m) => m.total));
  const textOf = (m: Mark) =>
    m.items.length === 1 ? `${m.items[0].merchant_name} ${whole(m.total)}` : `${m.items.length} spends ${whole(m.total)}`;
  const nameOf = (m: Mark) =>
    m.items.length === 1
      ? `${textOf(m)} at ${clock(m.minute)}`
      : `${m.items.length} spends, ${whole(m.total)}, at ${clock(m.minute)}: ${m.items
          .map((s) => `${s.merchant_name} ${whole(s.amount)}`)
          .join(", ")}`;

  // Where a mark's label sits: centred on its dot, pushed in from the
  // strip's ends so it isn't cut off. `shift` is how far it was pushed.
  const spanOf = (m: Mark) => {
    const x = share(m.minute) * width;
    const w = Math.min(LABEL_MAX, textOf(m).length * LABEL_CHAR);
    const centre = Math.min(Math.max(x, w / 2), Math.max(width - w / 2, w / 2));
    return { from: centre - w / 2, to: centre + w / 2, shift: centre - x };
  };
  const clash = (a: { from: number; to: number }, b: { from: number; to: number }) =>
    a.from <= b.to + LABEL_GAP && a.to >= b.from - LABEL_GAP;
  // Labels for the biggest three, skipping any that would run into a
  // bigger one's.
  const labelled = new Map<string, { from: number; to: number }>();
  [...marks]
    .sort((a, b) => b.total - a.total)
    .forEach((m) => {
      const span = spanOf(m);
      if (labelled.size < 3 && [...labelled.values()].every((t) => !clash(span, t))) labelled.set(m.id, span);
    });
  // A hovered mark always shows its label; any label it would run into
  // steps aside while it does.
  const hovered = marks.find((m) => m.id === hover);
  const hoveredSpan = hovered ? spanOf(hovered) : null;
  const shows = (m: Mark) =>
    m.id === hover || (labelled.has(m.id) && !(hoveredSpan && clash(labelled.get(m.id)!, hoveredSpan)));

  // "now" and the end labels give way to the call's label.
  const clearOfNode = (m: number, by: number) => node == null || Math.abs(share(m) - share(node)) > by;

  // Fivo keeps ringing for a while after the set time; past that, no call is coming.
  const waiting = call.kind === "due" && now < call.at + DIAL_WINDOW;
  const status = (() => {
    switch (call.kind) {
      case "settled":
        return `Settled at ${clock(call.at)} · ${call.logged} logged on the call`;
      case "calling":
        return "Fivo is calling now";
      case "missed":
        return "Missed tonight's call";
      case "due":
        return now < call.at
          ? `Fivo calls at ${clock(call.at)}`
          : waiting
            ? "Tonight's call hasn't happened yet"
            : "Tonight's call didn't happen";
      case "demo":
        return `Fivo would call at ${clock(call.at)} · off in the demo`;
      case "none":
        return "No call today";
      case "unknown":
        return "Couldn't check tonight's call";
      case "checking":
        return "";
    }
  })();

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

        {/* The evening call: the day's end. Under the spends, and not in the
            pointer's way, so a spend made around the call can be reached. */}
        {node != null && (
          <div
            className="pointer-events-none absolute top-[52px]"
            style={{ left: at(node) }}
            data-testid="tonight-call"
            data-call={call.kind}
          >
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
              {clock(node)}
            </span>
          </div>
        )}

        {/* Spends at their time of day, sized by amount. */}
        {marks.map((m) => {
          const size = 8 + 14 * Math.sqrt(m.total / max);
          return (
            <div key={m.id} className="absolute top-[52px] z-10" style={{ left: at(m.minute) }} data-testid="tonight-spend">
              <button
                type="button"
                aria-label={nameOf(m)}
                onMouseEnter={() => setHover(m.id)}
                onMouseLeave={() => setHover(null)}
                onFocus={() => setHover(m.id)}
                onBlur={() => setHover(null)}
                className="absolute -translate-x-1/2 -translate-y-1/2 rounded-full"
                style={{
                  width: size,
                  height: size,
                  background: "var(--color-on-surface)",
                  boxShadow: "0 0 0 2px var(--color-surface-container)",
                }}
              />
              {shows(m) && (
                <span
                  data-testid="tonight-label"
                  className="absolute overflow-hidden text-ellipsis whitespace-nowrap text-[12px] text-on-surface-variant"
                  style={{
                    maxWidth: LABEL_MAX,
                    transform: `translate(calc(-50% + ${Math.round(spanOf(m).shift)}px), -38px)`,
                  }}
                >
                  {m.items.length === 1 ? m.items[0].merchant_name : `${m.items.length} spends`}{" "}
                  <span className="text-on-surface">{whole(m.total)}</span>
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

        {/* The ends, unless the call's or now's label would sit on them. */}
        {(node == null || share(node) > 0.12) && share(now) > 0.1 && (
          <span className="absolute left-0 top-[72px] text-[11px] text-on-surface-muted">{clock(start)}</span>
        )}
        {(node == null || share(node) < 0.82) && (
          <span className="absolute right-0 top-[72px] text-[11px] text-on-surface-muted">{clock(end)}</span>
        )}
      </div>

      {/* What was said on a call: named here, not placed on the day's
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
      {spreadShare > 0 && (
        <p className="mt-3 text-[12px] text-on-surface-variant" data-testid="today-spread">
          Today includes <span className="text-on-surface">{whole(spreadShare)}</span> for purchases spread over
          months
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
