"use client";

import {
  ApiError,
  getPortfolio,
  inviteBorrower,
  type BorrowerRow,
  type LenderDue,
  type PortfolioResponse,
} from "@fivo/api";
import Link from "next/link";
import { useEffect, useState } from "react";

import { LenderShell, flagTone, money, nearestDue, pct } from "@/components/lender-shell";
import { dueLabel } from "@/components/next-dues-card";

type Filter = "flagged" | "all" | "on_track";

/**
 * The lender's early-warning board: portfolio KPIs and borrowers ranked by
 * risk, each with plain-language flags. Weekly totals only — the board
 * never shows a borrower's individual purchases.
 */
export default function LenderBoardPage() {
  return (
    <LenderShell>
      <Board />
    </LenderShell>
  );
}

function Board() {
  const [data, setData] = useState<PortfolioResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("flagged");

  useEffect(() => {
    getPortfolio()
      .then(setData)
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : "Couldn't load the portfolio"),
      );
  }, []);

  if (error) {
    return (
      <p data-testid="lender-error" className="text-[14px] text-error">
        {error}
      </p>
    );
  }
  if (!data) return <p className="ui-meta">Loading the portfolio…</p>;

  const { lender, kpis, borrowers } = data;
  const shown = borrowers.filter((b) =>
    filter === "all" ? true : filter === "flagged" ? b.risk > 0 : b.risk === 0,
  );

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 data-testid="lender-name" className="text-[22px] font-semibold text-on-surface">
            {lender.name}
          </h1>
          <p className="ui-meta">
            {lender.branch}
            {lender.is_demo ? " · demo branch, made-up borrowers" : ""}
          </p>
        </div>
        {!lender.is_demo && <InviteForm />}
      </div>

      <p className="ui-meta max-w-3xl">
        Borrowers chose to share their weekly totals with you from the Fivo app. You see money in
        and out, check-ins, dues and what they said on their calls — never what they bought.
      </p>

      <section
        data-testid="lender-kpis"
        className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-outline-variant bg-outline-variant sm:grid-cols-4"
      >
        <Kpi label="Sharing with you" value={String(kpis.enrolled)} note={kpis.invited ? `${kpis.invited} invited` : undefined} />
        <Kpi label="Checked in this week" value={pct(kpis.checkin_rate)} />
        <Kpi label="Need attention" value={String(kpis.flagged)} tone={kpis.flagged ? "warn" : undefined} />
        <Kpi
          label="Avg EMI / income"
          value={pct(kpis.avg_emi_ratio)}
          note={`${money(kpis.due_this_week)} due in 3 days`}
        />
      </section>

      <section className="ui-panel">
        <div className="ui-panel-header flex-wrap gap-2">
          <h2 className="ui-panel-title">Borrowers</h2>
          <div role="radiogroup" aria-label="Show" className="flex gap-1">
            {(
              [
                ["flagged", `Need attention (${kpis.flagged})`],
                ["on_track", "On track"],
                ["all", "All"],
              ] as const
            ).map(([value, label]) => (
              <button
                key={value}
                type="button"
                role="radio"
                aria-checked={filter === value}
                data-testid={`lender-filter-${value}`}
                onClick={() => setFilter(value)}
                className={`ui-btn ui-btn-sm ${filter === value ? "ui-btn-primary" : "ui-btn-ghost"}`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
        <div className="hidden grid-cols-[1.4fr_0.8fr_0.8fr_0.7fr_1fr_2fr] gap-3 border-b border-outline-variant px-4 py-2 text-[12px] uppercase tracking-wide text-on-surface-variant md:grid">
          <span>Borrower</span>
          <span className="text-right">In / wk</span>
          <span className="text-right">Out / wk</span>
          <span className="text-right">Check-ins</span>
          <span>Next EMI</span>
          <span>Flags</span>
        </div>
        <ul data-testid="lender-rows">
          {shown.map((b) => (
            <BorrowerLine key={b.user_id} b={b} />
          ))}
          {shown.length === 0 && (
            <li className="ui-meta px-4 py-8 text-center">Nobody here right now.</li>
          )}
        </ul>
      </section>
    </div>
  );
}

function Kpi({
  label,
  value,
  note,
  tone,
}: {
  label: string;
  value: string;
  note?: string;
  tone?: "warn";
}) {
  return (
    <div className="bg-surface-container px-4 py-3">
      <p className="ui-meta">{label}</p>
      <p className={`ui-num text-[22px] font-semibold ${tone === "warn" ? "text-tertiary" : "text-on-surface"}`}>
        {value}
      </p>
      {note && <p className="ui-meta">{note}</p>}
    </div>
  );
}

function DueText({ due }: { due: LenderDue | null }) {
  if (!due) return <span className="ui-meta">—</span>;
  return (
    <span className={due.status === "overdue" ? "text-error" : "text-on-surface"}>
      {money(due.amount_due)}{" "}
      <span className="ui-meta">
        {dueLabel({ ...due, is_active: true } as never).toLowerCase()}
      </span>
    </span>
  );
}

function BorrowerLine({ b }: { b: BorrowerRow }) {
  return (
    <li className="border-b border-outline-variant last:border-b-0">
      <Link
        href={`/lender/borrower?id=${b.user_id}`}
        data-testid="lender-row"
        className="grid grid-cols-2 gap-x-3 gap-y-1 px-4 py-3 hover:bg-surface-container-high md:grid-cols-[1.4fr_0.8fr_0.8fr_0.7fr_1fr_2fr] md:items-center"
      >
        <span className="font-medium text-on-surface">{b.name}</span>
        <span className="ui-num text-right text-on-surface md:order-none">
          <span className="ui-meta md:hidden">in </span>
          {money(b.income_week)}
        </span>
        <span className="ui-num text-on-surface md:text-right">
          <span className="ui-meta md:hidden">out </span>
          {money(b.spend_week)}
        </span>
        <span className="ui-num text-right text-on-surface">
          {b.checkins}/{b.checkins_expected}
          <span className="ui-meta md:hidden"> check-ins</span>
        </span>
        <span className="col-span-2 md:col-span-1">
          <DueText due={nearestDue(b.dues)} />
        </span>
        <span className="col-span-2 flex flex-wrap gap-1.5 md:col-span-1">
          {b.flags.length === 0 ? (
            <span className="ui-chip !border-primary/40 !text-primary">On track</span>
          ) : (
            b.flags.map((f) => (
              <span key={f.code} data-testid="lender-flag" className={`ui-chip ${flagTone(f.severity)}`}>
                {f.label}
              </span>
            ))
          )}
        </span>
      </Link>
    </li>
  );
}

function InviteForm() {
  const [phone, setPhone] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        setStatus(null);
        try {
          await inviteBorrower(phone.trim());
          setStatus("Invited — they'll see the request in their Fivo settings.");
          setPhone("");
        } catch (err) {
          setStatus(err instanceof ApiError ? err.message : "Couldn't invite them");
        }
      }}
      className="flex flex-wrap items-center gap-2"
    >
      <input
        type="tel"
        value={phone}
        onChange={(e) => setPhone(e.target.value)}
        placeholder="Borrower's phone"
        className="ui-input ui-num !w-48"
      />
      <button type="submit" className="ui-btn ui-btn-secondary">
        Invite
      </button>
      {status && <span className="ui-meta w-full">{status}</span>}
    </form>
  );
}
