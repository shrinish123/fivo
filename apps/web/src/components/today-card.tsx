"use client";

import {
  getDailySpend,
  getRecentTransactions,
  getStreak,
  listVoiceCalls,
  type TransactionResponse,
} from "@fivo/api";
import { useState } from "react";

import { useUser } from "@/components/user-provider";
import { useApi } from "@/hooks/use-api";
import { dateInZone, todayInZone } from "@/lib/dates";
import { formatCurrency } from "@/lib/format";

/**
 * Home's hero: today, read as a day that the evening call settles. The day's spend in large type, what's left per day, the streak,
 * and the Tonight strip: today's spends dropped at their time of day,
 * ending in the call. Before the call its node pulses; after, it says
 * when the call settled the day.
 */

// The strip runs 6 am to 11 pm, stretched to fit a spend or a call outside
// those hours (a chai after midnight), in whole hours.
const DAY_START = 6 * 60;
const DAY_END = 23 * 60;

export function TodayCard({ refreshKey }: { refreshKey: number }) {
  const { user } = useUser();
  const tz = user?.timezone || undefined;
  const daily = useApi(() => getDailySpend(), [refreshKey]);
  const recent = useApi(() => getRecentTransactions(30), [refreshKey]);
  const streak = useApi(() => getStreak(), [refreshKey]);
  const calls = useApi(() => listVoiceCalls(), [refreshKey]);

  const data = daily.data;
  const currency = data?.currency ?? user?.preferred_currency ?? "INR";
  const whole = (n: number) => formatCurrency(Math.round(n), currency).replace(/\.00$/, "");
  const today = todayInZone(tz);

  if (!data) {
    return (
      <section className="ui-panel hero-card mb-6 p-5">
        <div className="h-36 animate-pulse rounded bg-surface-container-high" />
      </section>
    );
  }

  const days = data.spend.length;
  const todayIdx = data.today ? Number(data.today.slice(8, 10)) - 1 : days - 1;
  const spentToday = data.spend[todayIdx] ?? 0;
  const spentMonth = data.spend.reduce((a, v) => a + v, 0);
  const daysLeft = days - todayIdx;
  const perDay = data.budget != null ? Math.max(0, data.budget - spentMonth) / daysLeft : null;

  const todays = (recent.data ?? []).filter(
    (t) => t.transaction_type === "expense" && dateInZone(t.occurred_at, tz) === today,
  );
  const callAt = minutesOf(user?.daily_call_time) ?? 20 * 60 + 30;
  const settled = (calls.data ?? []).find(
    (c) => c.kind === "daily" && c.call_date === today && c.status === "completed",
  );
  const settledAt = settled
    ? minutesInZone(new Date(new Date(settled.created_at).getTime() + (settled.duration_seconds ?? 0) * 1000), tz)
    : null;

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
          <div className="pb-1 sm:text-right">
            <p className="figure-num text-[28px] leading-none text-on-surface">{streak.data.current}</p>
            <p className="mt-1 text-[13px] text-on-surface-variant">
              {streak.data.current === 1 ? "day" : "days"} logged in a row
            </p>
            <div className="mt-2 flex gap-1 sm:justify-end" aria-hidden>
              {streak.data.days.slice(-7).map((d) => (
                <span
                  key={d.date}
                  className="size-2 rounded-full"
                  style={{
                    background:
                      d.status === "done"
                        ? "var(--color-budget-ok)"
                        : d.status === "today"
                          ? "var(--color-voice)"
                          : "var(--color-surface-container-highest)",
                  }}
                />
              ))}
            </div>
          </div>
        )}
      </div>

      <TonightStrip
        spends={todays}
        callAt={callAt}
        settledAt={settledAt}
        settledCount={settled?.expense_count ?? 0}
        tz={tz}
        whole={whole}
      />
    </section>
  );
}

function TonightStrip({
  spends,
  callAt,
  settledAt,
  settledCount,
  tz,
  whole,
}: {
  spends: TransactionResponse[];
  callAt: number;
  settledAt: number | null;
  settledCount: number;
  tz: string | undefined;
  whole: (n: number) => string;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const now = minutesInZone(new Date(), tz);
  const node = settledAt ?? callAt;
  const times = spends.map((s) => minutesInZone(new Date(s.occurred_at), tz));
  const start = Math.floor(Math.min(DAY_START, node, ...times) / 60) * 60;
  const end = Math.ceil(Math.max(DAY_END, node, ...times) / 60) * 60;
  const share = (m: number) => (Math.min(Math.max(m, start), end) - start) / (end - start);
  const at = (m: number) => `${share(m) * 100}%`;
  const max = Math.max(1, ...spends.map((s) => s.amount));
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

  return (
    <div className="mt-6 border-t border-outline-variant/70 px-5 pb-5 pt-4">
      <div className="mb-3 flex items-baseline justify-between">
        <p className="text-[13px] font-medium text-on-surface">Tonight</p>
        <p className="text-[13px] text-on-surface-variant" data-testid="tonight-status">
          {settledAt != null
            ? `Settled at ${clock(settledAt)} · ${settledCount} logged on the call`
            : now < callAt
              ? `Fivo calls at ${clock(callAt)}`
              : "Tonight's call hasn't happened yet"}
        </p>
      </div>

      {/* Not an image: the spends on it are buttons, each with its own name. */}
      <p className="sr-only" data-testid="tonight-summary">
        {spends.length} {spends.length === 1 ? "spend" : "spends"} today, by time of day.
      </p>
      <div className="relative h-[92px]">
        {/* The day's line, morning to night; past the call, it's done. */}
        <div className="absolute inset-x-0 top-[52px] h-px bg-outline-variant" />
        <div
          className="absolute left-0 top-[51px] h-[3px] rounded-full"
          style={{ width: at(Math.min(now, end)), background: "color-mix(in srgb, var(--color-on-surface) 35%, transparent)" }}
        />

        {/* Spends at their time of day, sized by amount. */}
        {spends.map((s, i) => {
          const m = times[i];
          const size = 8 + 14 * Math.sqrt(s.amount / max);
          const show = labelled.has(s.id) || hover === s.id;
          return (
            <div key={s.id} className="absolute top-[52px]" style={{ left: at(m) }}>
              <button
                type="button"
                aria-label={`${s.merchant_name} ${whole(s.amount)} at ${clock(m)}`}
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
              {show && (
                <span className="absolute -translate-x-1/2 -translate-y-[38px] whitespace-nowrap text-[12px] text-on-surface-variant">
                  {s.merchant_name} <span className="text-on-surface">{whole(s.amount)}</span>
                </span>
              )}
            </div>
          );
        })}

        {/* Now. */}
        {now > start && now < end && (
          <div className="absolute top-[34px] h-9 w-px bg-on-surface-variant/60" style={{ left: at(now) }}>
            {share(now) > 0.1 && share(now) < 0.9 && Math.abs(share(now) - share(node)) > 0.1 && (
              <span className="absolute left-1/2 top-[40px] -translate-x-1/2 text-[11px] text-on-surface-muted">now</span>
            )}
          </div>
        )}

        {/* The evening call: the day's end. */}
        <div className="absolute top-[52px]" style={{ left: at(node) }}>
          <span
            className={`absolute grid size-8 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full ${
              settledAt == null ? "voice-pulse" : ""
            }`}
            style={{
              background: settledAt != null ? "var(--color-budget-ok)" : "var(--color-voice)",
              color: "var(--color-on-voice)",
            }}
            aria-hidden
          >
            <VoiceBars />
          </span>
          <span className="absolute -translate-x-1/2 translate-y-[22px] whitespace-nowrap text-[12px] text-on-surface-variant">
            {clock(node)}
          </span>
        </div>

        {/* The ends, unless the call's or now's label would sit on them. */}
        {share(node) > 0.12 && share(now) > 0.1 && (
          <span className="absolute left-0 top-[72px] text-[11px] text-on-surface-muted">{clock(start)}</span>
        )}
        {share(node) < 0.82 && (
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

function minutesInZone(when: Date, tz: string | undefined): number {
  const parts = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: tz }).formatToParts(when);
  const h = Number(parts.find((p) => p.type === "hour")?.value ?? 0);
  const m = Number(parts.find((p) => p.type === "minute")?.value ?? 0);
  return h * 60 + m;
}

function clock(minutes: number): string {
  const h = Math.floor(minutes / 60) % 24;
  const m = minutes % 60;
  const suffix = h < 12 ? "am" : "pm";
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return m ? `${h12}:${String(m).padStart(2, "0")} ${suffix}` : `${h12} ${suffix}`;
}
