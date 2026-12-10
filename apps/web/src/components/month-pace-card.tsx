"use client";

import { type DailySpendResponse, getDailySpend } from "@fivo/api";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";

import { useApi } from "@/hooks/use-api";
import { formatCurrency } from "@/lib/format";

/**
 * Home's "This month": how much has gone out, whether that is on pace for
 * the monthly budget, and the month so far as a chart (cumulative spend
 * against last month and the budget's straight-line pace) with a strip of
 * the month's days under it, shaded by spend and marked where something
 * was logged. Spend is amber (the app's spend colour), last month the
 * de-emphasis grey; text stays in the text colours.
 */

const H = 184; // chart height in px
const M = { top: 14, right: 44, bottom: 22, left: 44 };
const SPEND = "var(--color-chart-spend)";
const LAST = "var(--color-outline)";

type Props = {
  refreshKey: number;
  currency: string;
  balance: number | null;
  accounts: number | null;
  income: number | null;
};

export function MonthPaceCard({ refreshKey, currency, balance, accounts, income }: Props) {
  const daily = useApi(() => getDailySpend(), [refreshKey]);
  const data = daily.data;
  const label = data ? monthLabel(data.month) : "";

  return (
    <section data-testid="month-pace" className="ui-panel mb-6">
      <div className="ui-panel-header">
        <h2 className="ui-panel-title">This month</h2>
        {label && <span className="ui-meta">{label}</span>}
      </div>
      {daily.loading && !data ? (
        <div className="grid gap-6 p-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
          <div className="h-24 animate-pulse rounded bg-surface-container-high" />
          <div className="h-48 animate-pulse rounded bg-surface-container-high" />
        </div>
      ) : daily.error || !data ? (
        <p className="px-4 py-6 text-[13px] text-error">{daily.error ?? "Couldn't load this month."}</p>
      ) : (
        <PaceBody data={data} currency={currency} balance={balance} accounts={accounts} income={income} />
      )}
    </section>
  );
}

function PaceBody({
  data,
  currency,
  balance,
  accounts,
  income,
}: Omit<Props, "refreshKey"> & { data: DailySpendResponse }) {
  const m = useMemo(() => model(data), [data]);
  const whole = (n: number) => formatCurrency(Math.round(n), currency).replace(/\.00$/, "");

  return (
    <div className="grid gap-6 p-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
      <div className="flex min-w-0 flex-col">
        <p className="ui-label">Spent so far</p>
        <p
          data-testid="month-spent"
          className="ui-num mt-1 text-[34px] font-semibold leading-none tracking-[-0.03em] text-on-surface"
        >
          {whole(m.spent)}
        </p>
        {data.budget != null ? (
          <>
            <p className="ui-num mt-2 text-[13.5px] text-on-surface">
              {m.spent <= data.budget
                ? `${whole(data.budget - m.spent)} left of ${whole(data.budget)}`
                : `${whole(m.spent - data.budget)} over your ${whole(data.budget)} budget`}
            </p>
            <p className="ui-meta ui-num mt-0.5">{paceLine(m, data.budget, whole)}</p>
          </>
        ) : (
          <p className="ui-meta mt-2">
            No monthly budget yet.{" "}
            <Link href="/app/settings/" className="underline underline-offset-2">
              Set one
            </Link>{" "}
            to see your pace.
          </p>
        )}
        {m.lastAtSameDay != null && (
          <p className="ui-meta ui-num mt-0.5" data-testid="month-vs-last">
            {lastMonthLine(m.spent, m.lastAtSameDay, whole)}
          </p>
        )}

        <dl className="mt-auto grid grid-cols-2 gap-3 border-t border-outline-variant pt-3 max-lg:mt-4">
          <div>
            <dt className="ui-meta">Balance</dt>
            <dd className="ui-num mt-0.5 text-[14px] font-medium text-on-surface">
              {balance == null ? "…" : whole(balance)}
            </dd>
            {accounts != null && (
              <dd className="ui-meta">
                {accounts} {accounts === 1 ? "account" : "accounts"}
              </dd>
            )}
          </div>
          <div>
            <dt className="ui-meta">Income</dt>
            <dd className="ui-num mt-0.5 text-[14px] font-medium text-on-surface">
              {income == null ? "…" : whole(income)}
            </dd>
          </div>
        </dl>
      </div>

      <PaceChart data={data} m={m} whole={whole} currency={currency} />
    </div>
  );
}

type Model = {
  days: number;
  todayIdx: number; // last day with data to draw (today, or the month's end)
  cum: number[];
  lastCum: number[];
  spent: number;
  lastAtSameDay: number | null;
  maxDay: number;
};

function model(data: DailySpendResponse): Model {
  const days = data.spend.length;
  const todayIdx = data.today ? Number(data.today.slice(8, 10)) - 1 : days - 1;
  const cum: number[] = [];
  data.spend.forEach((v, i) => cum.push((cum[i - 1] ?? 0) + v));
  const lastCum: number[] = [];
  data.previous_spend.forEach((v, i) => lastCum.push((lastCum[i - 1] ?? 0) + v));
  const sameDay = Math.min(todayIdx, lastCum.length - 1);
  return {
    days,
    todayIdx,
    cum,
    lastCum,
    spent: cum[todayIdx] ?? 0,
    lastAtSameDay: lastCum.length && lastCum[lastCum.length - 1] > 0 ? lastCum[sameDay] : null,
    maxDay: Math.max(0, ...data.spend.slice(0, todayIdx + 1)),
  };
}

function paceLine(m: Model, budget: number, whole: (n: number) => string): string {
  const pace = (budget * (m.todayIdx + 1)) / m.days;
  const diff = m.spent - pace;
  const left = m.days - m.todayIdx - 1;
  const days = left > 0 ? ` · ${left} ${left === 1 ? "day" : "days"} to go` : "";
  if (Math.abs(diff) < budget * 0.02) return `Right on your budget's pace${days}`;
  return `${whole(Math.abs(diff))} ${diff < 0 ? "below" : "above"} your budget's pace${days}`;
}

function lastMonthLine(spent: number, last: number, whole: (n: number) => string): string {
  const diff = spent - last;
  if (Math.abs(diff) < 1) return "Same as by this day last month";
  return `${whole(Math.abs(diff))} ${diff < 0 ? "less" : "more"} than by this day last month`;
}

function PaceChart({
  data,
  m,
  whole,
  currency,
}: {
  data: DailySpendResponse;
  m: Model;
  whole: (n: number) => string;
  currency: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const width = useWidth(ref);
  const [hover, setHover] = useState<number | null>(null);

  const plotW = Math.max(120, width - M.left - M.right);
  const plotH = H - M.top - M.bottom;
  // Last month is drawn only if it had any spending to compare with.
  const shown = m.lastAtSameDay != null ? Math.min(m.lastCum.length, m.days) : 0;
  const top = niceMax(
    Math.max(m.spent, data.budget ?? 0, ...m.lastCum.slice(0, shown), m.cum[m.days - 1] ?? 0),
  );
  const x = (i: number) => M.left + (m.days > 1 ? (i / (m.days - 1)) * plotW : 0);
  const y = (v: number) => M.top + plotH - (v / top) * plotH;
  const ticks = [0, top / 2, top];

  const linePath = (vals: number[]) => vals.map((v, i) => `${i ? "L" : "M"}${x(i)},${y(v)}`).join("");
  const thisVals = m.cum.slice(0, m.todayIdx + 1);
  const lastVals = m.lastCum.slice(0, shown);
  const area = `${linePath(thisVals)}L${x(thisVals.length - 1)},${y(0)}L${x(0)},${y(0)}Z`;
  const step = m.days > 1 ? plotW / (m.days - 1) : plotW;
  const year = Number(data.month.slice(0, 4));
  const mon = Number(data.month.slice(5, 7));

  const onMove = (e: React.MouseEvent<SVGRectElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const i = Math.round(((e.clientX - box.left) / box.width) * (m.days - 1));
    setHover(Math.max(0, Math.min(m.days - 1, i)));
  };

  const tip = hover != null ? tooltipRows(hover) : null;
  function tooltipRows(i: number) {
    return {
      title: dayLabel(year, mon, i + 1),
      rows: [
        ...(i <= m.todayIdx
          ? [
              { key: "This month", value: whole(m.cum[i]), mark: SPEND },
              { key: "That day", value: whole(data.spend[i]), mark: null },
            ]
          : []),
        ...(i < shown ? [{ key: "Last month", value: whole(m.lastCum[i]), mark: LAST }] : []),
        ...(data.budget != null
          ? [{ key: "Budget pace", value: whole((data.budget * (i + 1)) / m.days), mark: "pace" as const }]
          : []),
      ],
      logged: data.logged[i] && i <= m.todayIdx,
    };
  }

  return (
    <div className="min-w-0">
      <div ref={ref} className="relative" onMouseLeave={() => setHover(null)}>
        <svg
          width="100%"
          height={H}
          role="img"
          aria-label={`Spending this month: ${whole(m.spent)} so far${
            m.lastAtSameDay != null ? `, ${whole(m.lastAtSameDay)} by this day last month` : ""
          }${data.budget != null ? `, against a ${whole(data.budget)} budget` : ""}.`}
        >
          {/* The picture's parts: its name above says what it shows, and the
              table below has every value. */}
          <g aria-hidden="true">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={M.left} x2={M.left + plotW} y1={y(t)} y2={y(t)} style={{ stroke: "var(--color-outline-variant)" }} strokeWidth={1} />
              <text x={M.left - 8} y={y(t) + 3.5} textAnchor="end" className="ui-num" style={{ fill: "var(--color-on-surface-variant)", fontSize: 11 }}>
                {compact(t, currency)}
              </text>
            </g>
          ))}
          {xTicks(m.days).map((i) => (
            <text key={i} x={x(i)} y={H - 6} textAnchor="middle" className="ui-num" style={{ fill: "var(--color-on-surface-variant)", fontSize: 11 }}>
              {i + 1}
            </text>
          ))}

          {data.budget != null && (
            <g>
              <line
                x1={x(0)}
                y1={y(data.budget / m.days)}
                x2={x(m.days - 1)}
                y2={y(data.budget)}
                style={{ stroke: "var(--color-on-surface-variant)" }}
                strokeWidth={1}
                strokeDasharray="3 4"
              />
              <text x={x(m.days - 1)} y={y(data.budget) - 6} textAnchor="end" style={{ fill: "var(--color-on-surface-variant)", fontSize: 11 }}>
                Budget {compact(data.budget, currency)}
              </text>
            </g>
          )}

          {lastVals.length > 1 && (
            <path d={linePath(lastVals)} fill="none" style={{ stroke: LAST }} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" opacity={0.7} />
          )}
          <path d={area} style={{ fill: SPEND }} opacity={0.1} />
          <path d={linePath(thisVals)} fill="none" style={{ stroke: SPEND }} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          <circle cx={x(m.todayIdx)} cy={y(m.spent)} r={4} style={{ fill: SPEND, stroke: "var(--color-surface-container)" }} strokeWidth={2} />
          <text x={x(m.todayIdx) + 8} y={y(m.spent) - 6} className="ui-num" style={{ fill: "var(--color-on-surface)", fontSize: 12, fontWeight: 600 }}>
            {compact(m.spent, currency)}
          </text>

          {hover != null && (
            <g pointerEvents="none">
              <line x1={x(hover)} x2={x(hover)} y1={M.top} y2={M.top + plotH} style={{ stroke: "var(--color-outline)" }} strokeWidth={1} />
              {hover <= m.todayIdx && (
                <circle cx={x(hover)} cy={y(m.cum[hover])} r={4} style={{ fill: SPEND, stroke: "var(--color-surface-container)" }} strokeWidth={2} />
              )}
              {hover < shown && (
                <circle cx={x(hover)} cy={y(m.lastCum[hover])} r={4} style={{ fill: LAST, stroke: "var(--color-surface-container)" }} strokeWidth={2} />
              )}
            </g>
          )}
          <rect
            x={M.left - step / 2}
            y={M.top}
            width={plotW + step}
            height={plotH}
            fill="transparent"
            onMouseMove={onMove}
            data-testid="month-pace-hit"
          />
          </g>
        </svg>

        {tip && hover != null && (
          <div
            role="status"
            className="pointer-events-none absolute top-1 z-10 min-w-[11rem] rounded-md border border-outline-variant bg-surface-container-highest px-3 py-2 shadow-lg"
            style={x(hover) > width / 2 ? { right: width - x(hover) + 12 } : { left: x(hover) + 12 }}
          >
            <p className="text-[12px] font-medium text-on-surface">{tip.title}</p>
            {tip.rows.map((r) => (
              <p key={r.key} className="ui-num mt-1 flex items-center justify-between gap-4 text-[12px] text-on-surface-variant">
                <span className="flex items-center gap-1.5">
                  {r.mark === "pace" ? (
                    <span className="inline-block w-2.5 border-t border-dashed border-on-surface-variant" aria-hidden />
                  ) : r.mark ? (
                    <span className="inline-block size-2 rounded-full" style={{ background: r.mark }} aria-hidden />
                  ) : (
                    <span className="inline-block size-2" aria-hidden />
                  )}
                  {r.key}
                </span>
                <span className="text-on-surface">{r.value}</span>
              </p>
            ))}
            {tip.logged && <p className="mt-1 text-[12px] text-on-surface-variant">Logged that day</p>}
          </div>
        )}
      </div>

      <MonthStrip data={data} m={m} x={x} step={step} width={width} year={year} mon={mon} whole={whole} hover={hover} setHover={setHover} />

      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-on-surface-variant">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-0.5 w-3 rounded" style={{ background: SPEND }} aria-hidden />
          This month
        </span>
        {lastVals.length > 1 && (
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-3 rounded opacity-70" style={{ background: LAST }} aria-hidden />
            Last month
          </span>
        )}
        {data.budget != null && (
          <span className="flex items-center gap-1.5">
            <span className="inline-block w-3 border-t border-dashed border-on-surface-variant" aria-hidden />
            Budget pace
          </span>
        )}
        <span className="flex items-center gap-1.5">
          <span className="inline-block size-1.5 rounded-full bg-primary" aria-hidden />
          Logged
        </span>
      </div>

      <table className="sr-only">
        <caption>Spending by day, {monthLabel(data.month)}</caption>
        <thead>
          <tr>
            <th scope="col">Day</th>
            <th scope="col">Spent that day</th>
            <th scope="col">Spent so far</th>
            <th scope="col">Logged</th>
          </tr>
        </thead>
        <tbody>
          {data.spend.slice(0, m.todayIdx + 1).map((v, i) => (
            <tr key={i}>
              <th scope="row">{dayLabel(year, mon, i + 1)}</th>
              <td>{whole(v)}</td>
              <td>{whole(m.cum[i])}</td>
              <td>{data.logged[i] ? "Yes" : "No"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** One cell per day under the chart, lined up with its x position:
 *  shaded by that day's spend (darker is more), outlined ahead of today,
 *  with a green dot under days that have something logged. */
function MonthStrip({
  data,
  m,
  x,
  step,
  width,
  year,
  mon,
  whole,
  hover,
  setHover,
}: {
  data: DailySpendResponse;
  m: Model;
  x: (i: number) => number;
  step: number;
  width: number;
  year: number;
  mon: number;
  whole: (n: number) => string;
  hover: number | null;
  setHover: (i: number | null) => void;
}) {
  const cell = Math.max(4, Math.min(22, step - 2));
  return (
    <div className="relative h-6" style={{ width }} data-testid="month-strip" onMouseLeave={() => setHover(null)}>
      {data.spend.map((v, i) => {
        const future = i > m.todayIdx;
        // Square root of the share of the biggest day: one big day (rent on
        // the 1st) doesn't wash every other day out to the palest shade.
        const level = future || v <= 0 || m.maxDay <= 0 ? 0 : Math.max(1, Math.ceil(4 * Math.sqrt(v / m.maxDay)));
        const fill = future
          ? "transparent"
          : level === 0
            ? "var(--color-surface-container-high)"
            : `color-mix(in srgb, var(--color-chart-spend) ${[0, 30, 50, 75, 100][level]}%, var(--color-surface-container))`;
        return (
          <div
            key={i}
            data-testid={`month-day-${i + 1}`}
            data-level={level}
            title={`${dayLabel(year, mon, i + 1)}${future ? "" : ` · ${whole(v)}${data.logged[i] ? " · logged" : ""}`}`}
            onMouseEnter={() => setHover(i)}
            className="absolute top-0 rounded-[3px]"
            style={{
              left: x(i) - cell / 2,
              width: cell,
              height: 14,
              background: fill,
              border: future ? "1px solid var(--color-outline-variant)" : undefined,
              boxShadow:
                i === m.todayIdx && data.today
                  ? "0 0 0 2px var(--color-surface-container), 0 0 0 3px var(--color-on-surface)"
                  : hover === i
                    ? "0 0 0 1px var(--color-on-surface-variant)"
                    : undefined,
            }}
          >
            {data.logged[i] && !future && (
              <span className="absolute left-1/2 top-[18px] size-1.5 -translate-x-1/2 rounded-full bg-primary" aria-hidden />
            )}
          </div>
        );
      })}
    </div>
  );
}

function useWidth(ref: React.RefObject<HTMLDivElement | null>): number {
  const [width, setWidth] = useState(640);
  useEffect(() => {
    const el = ref.current;
    // The observer reports the starting width too, on its first callback.
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width) || 640));
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
  return width;
}

function niceMax(v: number): number {
  if (v <= 0) return 1000;
  const raw = v * 1.08;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const nice = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((n) => n * mag >= raw) ?? 10;
  return nice * mag;
}

/** Axis and end-label amounts: 12K, 1.5L for rupees (lakh), 1.5M otherwise. */
function compact(v: number, currency: string): string {
  if (currency === "INR" && v >= 1_00_00_000) return `${+(v / 1_00_00_000).toFixed(1)}Cr`;
  if (currency === "INR" && v >= 1_00_000) return `${+(v / 1_00_000).toFixed(1)}L`;
  if (v >= 1_000_000) return `${+(v / 1_000_000).toFixed(1)}M`;
  if (v >= 1000) return `${+(v / 1000).toFixed(1)}K`;
  return `${Math.round(v)}`;
}

function xTicks(days: number): number[] {
  const out = [0, 7, 14, 21].filter((i) => i < days - 3);
  out.push(days - 1);
  return out;
}

function monthLabel(month: string): string {
  const [y, m] = month.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
}

function dayLabel(year: number, mon: number, day: number): string {
  return new Date(Date.UTC(year, mon - 1, day)).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}
