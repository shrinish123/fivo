"use client";

import { ApiError, getBorrowerDetail, type BorrowerDetailResponse } from "@fivo/api";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { LenderShell, flagTone, money, pct } from "@/components/lender-shell";
import { dueLabel, shortDate } from "@/components/next-dues-card";

/** One borrower, for their lender: 8 weeks of money in/out, check-ins,
 * dues and what they said about them. Aggregates only. */
export default function LenderBorrowerPage() {
  return (
    <LenderShell>
      {/* useSearchParams needs a Suspense boundary under static export. */}
      <Suspense fallback={<p className="ui-meta">Loading…</p>}>
        <Detail />
      </Suspense>
    </LenderShell>
  );
}

function Detail() {
  const id = useSearchParams().get("id") ?? "";
  const [data, setData] = useState<BorrowerDetailResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getBorrowerDetail(id)
      .then(setData)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Couldn't load"));
  }, [id]);

  if (error) return <p className="text-[14px] text-error">{error}</p>;
  if (!data) return <p className="ui-meta">Loading…</p>;

  return (
    <div data-testid="lender-borrower" className="flex flex-col gap-6">
      <Link href="/lender" className="ui-meta w-fit hover:text-on-surface">
        ← All borrowers
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-[22px] font-semibold text-on-surface">{data.name}</h1>
          <p className="ui-meta">
            Sharing weekly totals since{" "}
            {data.consented_at ? shortDate(data.consented_at.slice(0, 10)) : "—"}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {data.flags.length === 0 ? (
            <span className="ui-chip !border-primary/40 !text-primary">On track</span>
          ) : (
            data.flags.map((f) => (
              <span key={f.code} className={`ui-chip ${flagTone(f.severity)}`}>
                {f.label}
              </span>
            ))
          )}
        </div>
      </div>

      <section className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-outline-variant bg-outline-variant sm:grid-cols-4">
        <Stat label="Money in, this week" value={money(data.income_week)} />
        <Stat label="Money out, this week" value={money(data.spend_week)} />
        <Stat label="EMIs / income (month)" value={pct(data.emi_ratio)} note={`${money(data.emi_month)} a month`} />
        <Stat label="Check-ins this week" value={`${data.checkins}/${data.checkins_expected}`} />
      </section>

      <section className="ui-panel">
        <div className="ui-panel-header">
          <h2 className="ui-panel-title">Money in and out, last 8 weeks</h2>
        </div>
        <div className="px-4 py-4">
          <WeeksChart weeks={data.weeks} />
        </div>
      </section>

      <div className="grid gap-6 md:grid-cols-2">
        <section className="ui-panel">
          <div className="ui-panel-header">
            <h2 className="ui-panel-title">Check-ins, last 14 days</h2>
          </div>
          <div className="flex flex-col gap-3 px-4 py-4">
            <ol className="flex gap-1" aria-label="Check-ins, last 14 days">
              {data.checkin_days.map((d) => (
                <li
                  key={d.date}
                  title={`${shortDate(d.date)}: ${CHECKIN_LABEL[d.status] ?? d.status}`}
                  aria-label={`${shortDate(d.date)}: ${CHECKIN_LABEL[d.status] ?? d.status}`}
                  className={`h-4 min-w-0 flex-1 rounded-sm border ${CHECKIN_STYLE[d.status] ?? ""}`}
                />
              ))}
            </ol>
            <p className="ui-meta">
              A check-in is a day they logged money or finished their daily call.
            </p>
          </div>
        </section>

        <section className="ui-panel">
          <div className="ui-panel-header">
            <h2 className="ui-panel-title">Dues</h2>
          </div>
          <ul className="ui-list">
            {data.dues.map((d) => (
              <li key={d.name} className="ui-row flex-wrap">
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-on-surface">{d.name}</p>
                  <p className={`ui-meta ${d.status === "overdue" ? "!text-error" : ""}`}>
                    {money(d.amount_due)} {d.frequency} ·{" "}
                    {dueLabel({ ...d, is_active: true } as never)}
                  </p>
                  {d.promise && (
                    <p className="ui-meta mt-0.5 text-on-surface">
                      On the call:{" "}
                      {d.promise.intent === "will_pay"
                        ? `will pay${d.promise.pay_by ? ` by ${shortDate(d.promise.pay_by)}` : " on time"}`
                        : d.promise.intent === "partial"
                          ? `can pay ${money(d.promise.amount ?? 0)} for now`
                          : `can't pay this time${d.promise.reason ? ` — “${d.promise.reason}”` : ""}`}
                    </p>
                  )}
                </div>
              </li>
            ))}
            {data.dues.length === 0 && <li className="ui-meta px-4 py-4">No active loans.</li>}
          </ul>
          {data.payments.length > 0 && (
            <div className="border-t border-outline-variant px-4 py-3">
              <p className="ui-label mb-1.5">Recent payments</p>
              <ul className="flex flex-col gap-1">
                {data.payments.map((p) => (
                  <li key={`${p.loan}-${p.due_date}`} className="ui-num flex justify-between text-[13px]">
                    <span className="text-on-surface">
                      {shortDate(p.paid_on)} · {money(p.amount)}
                    </span>
                    <span className={p.late_days ? "text-tertiary" : "text-on-surface-variant"}>
                      {p.late_days ? `${p.late_days} day${p.late_days > 1 ? "s" : ""} late` : "on time"}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

const CHECKIN_STYLE: Record<string, string> = {
  done: "bg-primary border-primary",
  missed: "border-outline-variant",
  off: "border-dashed border-outline-variant opacity-50",
  today: "border-primary",
  before: "border-transparent bg-surface-container-high opacity-40",
};
const CHECKIN_LABEL: Record<string, string> = {
  done: "checked in",
  missed: "missed",
  off: "not a call day",
  today: "today",
  before: "before they joined",
};

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="bg-surface-container px-4 py-3">
      <p className="ui-meta">{label}</p>
      <p className="ui-num text-[20px] font-semibold text-on-surface">{value}</p>
      {note && <p className="ui-meta">{note}</p>}
    </div>
  );
}

const SERIES = [
  { key: "income", label: "Money in", color: "var(--color-chart-income)" },
  { key: "spend", label: "Money out", color: "var(--color-chart-spend)" },
] as const;

/** Paired bars per week on one axis; legend + fixed order (in, then out)
 * carry identity beside color; hover shows the week's numbers. */
function WeeksChart({ weeks }: { weeks: BorrowerDetailResponse["weeks"] }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(1, ...weeks.flatMap((w) => [w.income, w.spend]));
  const ticks = [0.5, 1].map((f) => Math.round((max * f) / 100) * 100);
  const last = weeks[weeks.length - 1];

  return (
    <figure className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-4 text-[13px] text-on-surface-variant">
        {SERIES.map((s) => (
          <span key={s.key} className="flex items-center gap-1.5">
            <span className="inline-block size-2.5 rounded-sm" style={{ background: s.color }} />
            {s.label}
          </span>
        ))}
        <span className="ui-meta ml-auto ui-num">
          This week: in {money(last.income)} · out {money(last.spend)}
        </span>
      </div>
      <div className="relative mt-2 h-48 pl-14">
        {ticks.map((t) => (
          <div
            key={t}
            className="pointer-events-none absolute inset-x-0 border-t border-outline-variant/60"
            style={{ bottom: `${(t / max) * 100}%` }}
          >
            <span className="ui-meta ui-num absolute -top-2 left-0 text-[11px] leading-none">
              {money(t)}
            </span>
          </div>
        ))}
        <div className="absolute inset-y-0 left-14 right-0 flex items-end gap-2 border-b border-outline-variant">
          {weeks.map((w, i) => (
            <div
              key={w.start}
              className="relative flex h-full min-w-0 flex-1 items-end justify-center gap-[2px] rounded-sm"
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover(i)}
              onBlur={() => setHover(null)}
              tabIndex={0}
              aria-label={`Week of ${shortDate(w.start)}: in ${money(w.income)}, out ${money(w.spend)}`}
            >
              {SERIES.map((s) => (
                <div
                  key={s.key}
                  className="w-1/3 max-w-5 rounded-t"
                  style={{
                    height: `${(w[s.key] / max) * 100}%`,
                    minHeight: w[s.key] > 0 ? 2 : 0,
                    background: s.color,
                    opacity: hover === null || hover === i ? 1 : 0.45,
                  }}
                />
              ))}
              {hover === i && (
                <div className="ui-panel absolute bottom-full z-10 mb-2 w-max px-3 py-2 text-[12px] shadow-lg">
                  <p className="font-medium text-on-surface">Week of {shortDate(w.start)}</p>
                  <p className="ui-num text-on-surface-variant">In {money(w.income)}</p>
                  <p className="ui-num text-on-surface-variant">Out {money(w.spend)}</p>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
      <div className="flex gap-2 pl-14">
        {weeks.map((w) => (
          <span key={w.start} className="ui-meta ui-num min-w-0 flex-1 truncate text-center text-[11px]">
            {shortDate(w.start)}
          </span>
        ))}
      </div>
      <table className="sr-only">
        <caption>Money in and out by week</caption>
        <thead>
          <tr>
            <th>Week of</th>
            <th>Money in</th>
            <th>Money out</th>
          </tr>
        </thead>
        <tbody>
          {weeks.map((w) => (
            <tr key={w.start}>
              <td>{w.start}</td>
              <td>{money(w.income)}</td>
              <td>{money(w.spend)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
