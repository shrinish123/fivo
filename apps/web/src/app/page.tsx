import Link from "next/link";

import { TryDemoButton } from "@/components/try-demo-button";

import { LandingFx } from "./_landing-fx";
import { Icon, type IconName } from "./_landing-icons";
import { BrandMark, LandingNav } from "./_landing-nav";
import "./landing.css";

/**
 * Marketing landing page. Lives at /, the dashboard lives at /app.
 *
 * One page, two sides: what a borrower gets (the call, the app) and what
 * their lender sees (the early-warning board), so a reader gets the whole
 * story — product and market — without leaving the page.
 *
 * Clean SaaS layout: Manrope throughout, an off-white page framed by
 * hairline rules, two-tone headings, split feature rows (copy left,
 * product mock on a soft gradient right) and a comparison table.
 * Styles live in landing.css, scoped under `.fl`.
 */
export const metadata = {
  title: "Fivo — the phone call that keeps borrowers on track",
  description:
    "Every evening Fivo rings your borrowers for a minute, in Hindi, Marathi, Tamil, Telugu, Bengali or English. They log what they spent and earned; you see trouble weeks before a missed EMI.",
};

export default function LandingPage() {
  return (
    <main className="fl min-h-[100dvh] overflow-x-clip">
      <AnnouncementBar />
      <LandingNav />
      {/* Hairline frame down the content column, like a ruled sheet. */}
      <div className="mx-auto max-w-[77rem] border-x border-[var(--fl-line)]">
        <Hero />
        <Numbers />
        <CallsSection />
        <BorrowersSection />
        <LendersSection />
        <Compare />
        <Privacy />
        <Founder />
        <FinalCta />
      </div>
      <Footer />
      <LandingFx />
    </main>
  );
}

function AnnouncementBar() {
  return (
    <div className="bg-[var(--fl-announce)] px-4 py-2.5 text-center text-[13.5px] text-white">
      <a href="#lenders" className="inline-flex items-center gap-2 hover:opacity-80">
        <span className="border-b border-white/60">
          New: the lender board — see a borrower&rsquo;s trouble weeks before a missed EMI
        </span>
        <Icon name="arrowRight" size={14} />
      </a>
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Hero
 * ────────────────────────────────────────────────────────────────────── */
function Hero() {
  return (
    <section id="top">
      <div className="grid gap-8 px-4 pb-14 pt-16 md:grid-cols-[1.25fr_1fr] md:gap-16 md:px-10 md:pb-16 md:pt-24">
        <div>
          <h1 className="fl-h1">The phone call that keeps borrowers on track</h1>
          <div className="mt-9 flex flex-wrap gap-3">
            <TryDemoButton className="fl-btn fl-btn-primary">
              Try it as a borrower
              <span className="fl-chip">
                <Icon name="arrowRight" size={13} />
              </span>
            </TryDemoButton>
            <TryDemoButton lender className="fl-btn fl-btn-outline">
              See the lender board
            </TryDemoButton>
          </div>
          <p className="mt-3 text-[13px] opacity-70">
            No signup. A sample week of calls, or a demo branch of 40 borrowers.
          </p>
        </div>
        <p className="fl-lead md:pt-3">
          Every evening Fivo rings for a minute, in Hindi, Marathi, Tamil, Telugu, Bengali or English.
          Borrowers say what they spent
          and earned, hear it read back, and say yes. They get a money habit that works on any
          phone. Their lender gets an early warning, weeks before a missed EMI.
        </p>
      </div>

      <div className="fl-air-sage relative overflow-hidden border-y border-[var(--fl-line)] px-4 pt-12 md:px-10 md:pt-16">
        <HeroCall />
      </div>
    </section>
  );
}

const HERO_TURNS: Array<{ who: "fivo" | "you"; text: string }> = [
  { who: "fivo", text: "Hi Sunita, Fivo here! What did you spend on today?" },
  { who: "you", text: "Sabzi 120, auto 40. Aur silai se 600 aaye." },
  { who: "fivo", text: "Sabzi 120, auto 40, and 600 in from tailoring. Save these?" },
  { who: "you", text: "Haan, save karo." },
  { who: "fivo", text: "Saved! Your ₹1,200 Sahyog EMI is due tomorrow — all set for it?" },
];

function HeroCall() {
  return (
    <div className="mx-auto grid max-w-[58rem] gap-5 md:grid-cols-[1.35fr_1fr]">
      <div className="fl-mock rounded-b-none">
        <div className="flex items-center gap-3 border-b border-[var(--fl-line)] px-5 py-4">
          <span className="flex size-9 items-center justify-center rounded-full bg-[var(--fl-ink)] text-[var(--fl-on-ink)]">
            <Icon name="phone" size={16} />
          </span>
          <div>
            <p className="text-[14px] font-medium">Fivo · daily check-in</p>
            <p className="text-[12px] text-[var(--fl-ink-3)]">On call · 0:41</p>
          </div>
          <Waveform />
        </div>
        <ol className="space-y-2.5 px-5 pb-8 pt-5">
          {HERO_TURNS.map((t, i) => (
            <li
              key={i}
              className={`fl-turn flex ${t.who === "you" ? "justify-end" : "justify-start"}`}
              style={{ animationDelay: `${400 + i * 700}ms` }}
            >
              <p
                className={`max-w-[85%] rounded-xl px-3.5 py-2 text-[14px] leading-snug ${
                  t.who === "you"
                    ? "bg-[var(--fl-ink)] text-[var(--fl-on-ink)]"
                    : "bg-[var(--fl-bg)] text-[var(--fl-ink)]"
                }`}
              >
                {t.text}
              </p>
            </li>
          ))}
        </ol>
      </div>

      <div
        className="fl-turn fl-mock self-end rounded-b-none md:self-start"
        style={{ animationDelay: `${400 + 3 * 700 + 200}ms` }}
      >
        <div className="flex items-center justify-between border-b border-[var(--fl-line)] px-5 py-4">
          <p className="text-[14px] font-medium">Saved on this call</p>
          <span className="inline-flex items-center gap-1 rounded-full bg-[var(--fl-accent-soft)] px-2 py-0.5 text-[11.5px] font-medium text-[var(--fl-accent-ink)]">
            <Icon name="check" size={12} />3 saved
          </span>
        </div>
        <ul className="divide-y divide-[var(--fl-line)] px-5">
          {(
            [
              ["Sabzi", "Food", "−₹120"],
              ["Auto", "Transport", "−₹40"],
              ["Tailoring", "Income", "+₹600"],
            ] as const
          ).map(([m, c, a]) => (
            <li key={m} className="flex items-center gap-3 py-3">
              <div>
                <p className="text-[14px] font-medium">{m}</p>
                <p className="text-[12px] text-[var(--fl-ink-3)]">{c}</p>
              </div>
              <span className="ml-auto inline-flex items-center gap-1 rounded border border-[var(--fl-line)] px-1.5 py-0.5 text-[11px] text-[var(--fl-ink-2)]">
                <Icon name="phone" size={11} />
                Call
              </span>
              <span
                className={`w-16 text-right text-[14px] font-medium tabular-nums ${a.startsWith("+") ? "text-[var(--fl-accent-ink)]" : ""}`}
              >
                {a}
              </span>
            </li>
          ))}
        </ul>
        <div className="flex items-center justify-between border-t border-[var(--fl-line)] px-5 py-4 text-[13px]">
          <span className="text-[var(--fl-ink-2)]">Next EMI</span>
          <span className="font-semibold tabular-nums">₹1,200 · tomorrow</span>
        </div>
      </div>
    </div>
  );
}

function Waveform() {
  return (
    <div className="ml-auto flex h-5 items-center gap-[3px]" aria-hidden>
      {[0, 0.15, 0.3, 0.1, 0.25].map((d, i) => (
        <span
          key={i}
          className="fl-bar block h-full w-[2.5px] rounded-full bg-[var(--fl-accent)]"
          style={{ animationDelay: `${d}s` }}
        />
      ))}
    </div>
  );
}

/* The market, in four numbers — sources in the footnote. */
function Numbers() {
  const items = [
    ["7.1 cr", "microfinance borrowers in India"],
    ["2.3% → 6.9%", "MFI credit costs, FY24 to FY25"],
    ["50%", "RBI's cap on repayments vs household income"],
    ["~₹100", "per borrower per year: a weekly 1-minute call"],
  ];
  return (
    <section aria-label="The market">
      <div className="grid grid-cols-2 md:grid-cols-4">
        {items.map(([v, l], i) => (
          <div
            key={l}
            className={`border-b border-[var(--fl-line)] px-4 py-8 md:px-10 ${i % 2 === 0 ? "border-r" : ""} ${i === 1 ? "md:border-r" : ""} ${i === 3 ? "md:border-r-0" : ""}`}
          >
            <p className="text-[clamp(1.6rem,2.6vw,2.2rem)] font-medium tracking-[-0.04em]">{v}</p>
            <p className="mt-1 text-[14px] text-[var(--fl-ink-2)]">{l}</p>
          </div>
        ))}
      </div>
      <p className="border-b border-[var(--fl-line)] px-4 py-3 text-[12px] text-[var(--fl-ink-3)] md:px-10">
        Sources: CRIF High Mark MicroLend, Dec 2025; ICRA via Business Standard, Sep 2025; RBI
        Master Direction on microfinance loans (2022); Fivo&rsquo;s cost at enterprise voice-AI rates
        (Inc42, Jul 2026).
      </p>
    </section>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Section header: two-tone heading left, lead copy right
 * ────────────────────────────────────────────────────────────────────── */
function SectionHeader({
  muted,
  strong,
  body,
  cta,
}: {
  muted: string;
  strong: string;
  body: string;
  cta?: React.ReactNode;
}) {
  return (
    <div className="fl-reveal grid gap-6 px-4 pb-12 pt-20 md:grid-cols-[1.25fr_1fr] md:gap-16 md:px-10 md:pt-28">
      <div>
        <h2 className="fl-h2">
          <span className="fl-mute">{muted} </span>
          {strong}
        </h2>
        {cta && <div className="mt-8">{cta}</div>}
      </div>
      <p className="fl-lead md:pt-12">{body}</p>
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * The calls — tabs + split feature rows
 * ────────────────────────────────────────────────────────────────────── */
interface CallRow {
  id: string;
  icon: IconName;
  label: string;
  title: string;
  body: string;
  link: { label: string; href: string };
  points: string[];
  air: string;
  mock: React.ReactNode;
}

const CALL_ROWS: CallRow[] = [
  {
    id: "checkin",
    icon: "phone",
    label: "Daily check-in",
    title: "One minute, at the time they pick",
    body: "Fivo opens with the only question that matters, takes spends and earnings in one breath, reads them back, and saves on a yes.",
    link: { label: "Try a check-in", href: "/talk" },
    points: [
      "Hindi, Marathi, Tamil, Telugu, Bengali or English",
      "Nothing saves until they say yes",
      "Asks what came in, not just what went out",
    ],
    air: "fl-air-sky",
    mock: <ReadbackMock />,
  },
  {
    id: "review",
    icon: "target",
    label: "Weekly review",
    title: "A look back, and one goal for the week",
    body: "On the day they choose, Fivo recaps the last seven days against the seven before, asks one question, and agrees a spending goal it follows up on every evening.",
    link: { label: "Try a review", href: "/talk?kind=review" },
    points: [
      "Recap in one line: total, top category, biggest spend",
      "One reflection question, never a lecture",
      "The goal shows on Home and comes up on calls",
    ],
    air: "fl-air-sage",
    mock: <ReviewMock />,
  },
  {
    id: "reminder",
    icon: "bell",
    label: "EMI reminder",
    title: "A kind reminder, an honest answer",
    body: "The day before an EMI or card bill is due, a short call: already paid, will pay, part of it, or not this week — and why. On the borrower's side, never a collector.",
    link: { label: "Try a reminder", href: "/talk?kind=reminder" },
    points: [
      "“Paid it” marks it paid by voice",
      "Promises and reasons saved, in their words",
      "Skipped when the daily call already covers it",
    ],
    air: "fl-air-dusk",
    mock: <ReminderMock />,
  },
];

function CallsSection() {
  return (
    <section id="calls" className="scroll-mt-16">
      <SectionHeader
        muted="Money diaries fail when you have to remember."
        strong="So Fivo calls."
        body="No app to open, no forms. Three short calls — one every evening, one each week, one before a due date — keep a borrower's money logged and their dues on time."
      />

      <div className="grid grid-cols-3 border-y border-[var(--fl-line)] bg-[var(--fl-panel)]">
        {CALL_ROWS.map((r, i) => (
          <a
            key={r.id}
            href={`#${r.id}`}
            className={`border-[var(--fl-line)] px-3 py-3.5 text-center text-[15px] transition-colors duration-300 hover:bg-[var(--fl-bg)] ${i < CALL_ROWS.length - 1 ? "border-r" : ""}`}
          >
            {r.label}
          </a>
        ))}
      </div>

      {CALL_ROWS.map((r) => (
        <FeatureRow key={r.id} row={r} />
      ))}
    </section>
  );
}

function FeatureRow({ row }: { row: CallRow }) {
  return (
    <article id={row.id} className="grid scroll-mt-16 border-b border-[var(--fl-line)] md:grid-cols-2">
      <div className="fl-reveal flex flex-col bg-[var(--fl-panel)] px-4 py-12 md:border-r md:border-[var(--fl-line)] md:px-12 md:py-14">
        <p className="fl-eyebrow">
          <Icon name={row.icon} size={16} />
          {row.label}
        </p>
        <h3 className="fl-h3 mt-7">{row.title}</h3>
        <p className="mt-3 text-[16.5px] leading-relaxed text-[var(--fl-ink-2)]">{row.body}</p>
        <a href={row.link.href} className="fl-link mt-5 self-start">
          <span>{row.link.label}</span>
          <Icon name="arrowRight" size={15} />
        </a>
        <ul className="mt-12 space-y-3 md:mt-auto md:pt-16">
          {row.points.map((p) => (
            <li key={p} className="flex items-start gap-3 text-[16px] text-[var(--fl-ink-2)]">
              <Icon name="check" size={17} className="mt-0.5 shrink-0 text-[var(--fl-ink)]" />
              {p}
            </li>
          ))}
        </ul>
      </div>
      <div className={`${row.air} flex items-center justify-center px-4 py-12 md:px-12`}>
        <div className="fl-reveal w-full max-w-[26rem]">{row.mock}</div>
      </div>
    </article>
  );
}

/* Product mocks — simplified renders of the real screens. */

function Bubble({ who, children }: { who: "fivo" | "you"; children: React.ReactNode }) {
  return (
    <p
      className={`w-fit max-w-[85%] rounded-xl px-3.5 py-2 text-[13.5px] ${
        who === "you" ? "ml-auto bg-[var(--fl-ink)] text-[var(--fl-on-ink)]" : "bg-[var(--fl-bg)]"
      }`}
    >
      {children}
    </p>
  );
}

function ReadbackMock() {
  return (
    <div className="fl-mock p-5">
      <div className="space-y-2.5">
        <Bubble who="fivo">Sabzi 120 and auto 40. Any money come in today?</Bubble>
        <Bubble who="you">Silai se 600.</Bubble>
        <Bubble who="fivo">Sabzi 120, auto 40, and 600 in. Save these?</Bubble>
        <Bubble who="you">Haan.</Bubble>
      </div>
      <div className="mt-4 flex items-center gap-2 rounded-lg bg-[var(--fl-accent-soft)] px-3 py-2 text-[12.5px] text-[var(--fl-accent-ink)]">
        <Icon name="check" size={14} />
        Saved 3 · in ₹600 · out ₹160
      </div>
    </div>
  );
}

function ReviewMock() {
  return (
    <div className="fl-mock p-5">
      <p className="text-[12px] uppercase tracking-[0.08em] text-[var(--fl-ink-3)]">Sunday review</p>
      <div className="mt-3 space-y-2.5">
        <Bubble who="fivo">Your week: ₹4,850 out, ₹5,900 in. Food was the biggest. How did it feel?</Bubble>
        <Bubble who="you">Too much outside food.</Bubble>
        <Bubble who="fivo">Food under ₹1,500 this week?</Bubble>
        <Bubble who="you">Okay.</Bubble>
      </div>
      <div className="mt-4 rounded-lg border border-[var(--fl-line)] px-3 py-2.5">
        <div className="flex items-baseline justify-between text-[13px]">
          <span className="font-medium">Food under ₹1,500</span>
          <span className="text-[var(--fl-ink-3)]">Starts tomorrow</span>
        </div>
        <span className="mt-2 block h-1.5 rounded-full bg-[var(--fl-bg)]">
          <span className="block h-1.5 w-[8%] rounded-full bg-[var(--fl-ink)]" />
        </span>
      </div>
    </div>
  );
}

function ReminderMock() {
  return (
    <div className="fl-mock p-5">
      <p className="text-[12px] uppercase tracking-[0.08em] text-[var(--fl-ink-3)]">EMI reminder · 31s</p>
      <div className="mt-3 space-y-2.5">
        <Bubble who="fivo">Quick reminder — your ₹1,200 Sahyog EMI is due tomorrow. Will you be able to pay it?</Bubble>
        <Bubble who="you">Is hafte mushkil hai, dukaan band thi.</Bubble>
        <Bubble who="fivo">Thanks for telling me — it helps to talk to your loan officer early.</Bubble>
      </div>
      <p className="mt-4 flex items-center gap-2 rounded-lg bg-[var(--fl-warn-soft)] px-3 py-2 text-[12.5px] text-[var(--fl-warn-ink)]">
        <Icon name="alert" size={14} />
        Saved: can&rsquo;t pay this week — &ldquo;shop was closed&rdquo;
      </p>
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Bordered cell grids (borrowers, lenders' flags, privacy)
 * ────────────────────────────────────────────────────────────────────── */
type Cell = { icon: IconName; title: string; body: string };

function CellGrid({ items }: { items: Cell[] }) {
  return (
    <div className="grid border-t border-[var(--fl-line)] bg-[var(--fl-panel)] md:grid-cols-3">
      {items.map((it, i) => {
        const lastRow = i >= items.length - (items.length % 3 || 3);
        return (
          <div
            key={it.title}
            className={`fl-reveal border-[var(--fl-line)] px-4 py-10 md:px-10 md:py-12 ${i < items.length - 1 ? "border-b" : ""} ${lastRow ? "md:border-b-0" : "md:border-b"} ${i % 3 < 2 && i < items.length - 1 ? "md:border-r" : ""}`}
          >
            <Icon name={it.icon} size={22} />
            <h3 className="mt-6 text-[19px] font-medium tracking-[-0.02em]">{it.title}</h3>
            <p className="mt-2.5 text-[15.5px] leading-relaxed text-[var(--fl-ink-2)]">{it.body}</p>
          </div>
        );
      })}
    </div>
  );
}

function BorrowersSection() {
  return (
    <section id="borrowers" className="scroll-mt-16">
      <SectionHeader
        muted="For the borrower,"
        strong="a free money habit that sticks."
        body="Everything a borrower needs to stay on top of a week, from a call and a simple app. Every call is opt-in: they pick the days, the time, and what Fivo brings up."
        cta={
          <TryDemoButton className="fl-btn fl-btn-primary">
            Try it as a borrower
            <span className="fl-chip">
              <Icon name="arrowRight" size={13} />
            </span>
          </TryDemoButton>
        }
      />
      <CellGrid
        items={[
          {
            icon: "bank",
            title: "Loans, EMIs and cards",
            body: "Weekly, fortnightly or monthly EMIs and card bills with their due dates. Mark paid in the app, or just say “paid it” on a call.",
          },
          {
            icon: "flame",
            title: "A streak worth keeping",
            body: "Days in a row with the day logged. Days without a call don't break it, and an empty yesterday can be caught up on the next call.",
          },
          {
            icon: "target",
            title: "A goal for the week",
            body: "Set on the weekly review, tracked on Home, and mentioned in one line after each evening's spends.",
          },
          {
            icon: "translate",
            title: "In their language",
            body: "Hindi, Marathi, Tamil, Telugu, Bengali or English. Start in one, switch mid-call just by speaking another — Hinglish is fine. Works on any phone that can take a call, no smartphone needed.",
          },
          {
            icon: "phone",
            title: "Missed it? It rings again",
            body: "If they don't pick up, Fivo tries once more after 15, 30 or 60 minutes — never after 11 pm.",
          },
          {
            icon: "check",
            title: "Nothing saved without a yes",
            body: "Every item is read back first. Correct it out loud — “chai was 50” — before anything touches their ledger.",
          },
        ]}
      />
    </section>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Lenders — the early-warning board
 * ────────────────────────────────────────────────────────────────────── */
const BOARD_ROWS: Array<{
  name: string;
  inWk: string;
  outWk: string;
  due: string;
  flags: Array<[string, "high" | "med"]>;
}> = [
  {
    name: "Asha P.",
    inWk: "₹1,750",
    outWk: "₹1,140",
    due: "₹2,130 · overdue 2 days",
    flags: [
      ["EMI overdue", "high"],
      ["Said can't pay: work stopped", "high"],
    ],
  },
  {
    name: "Neeta T.",
    inWk: "₹610",
    outWk: "₹450",
    due: "₹1,460 · tomorrow",
    flags: [
      ["Income down 34%", "med"],
      ["Missed 6 check-ins", "med"],
    ],
  },
  { name: "Lata S.", inWk: "₹3,810", outWk: "₹2,400", due: "₹2,660 · 28 Oct", flags: [["EMIs 62% of income", "high"]] },
  { name: "Meena D.", inWk: "₹4,800", outWk: "₹3,100", due: "₹1,200 · 30 Oct", flags: [] },
];

function BoardMock() {
  return (
    <div className="fl-mock overflow-hidden">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[var(--fl-line)] px-5 py-4">
        <p className="text-[15px] font-medium">Sahyog Microfinance · Hadapsar</p>
        <p className="text-[12px] text-[var(--fl-ink-3)]">Weekly totals only, with consent</p>
      </div>
      <div className="grid grid-cols-2 border-b border-[var(--fl-line)] sm:grid-cols-4">
        {[
          ["40", "sharing"],
          ["86%", "checked in"],
          ["15", "need attention"],
          ["35%", "avg EMI / income"],
        ].map(([v, l], i) => (
          <div key={l} className={`border-[var(--fl-line)] px-5 py-3 ${i < 3 ? "sm:border-r" : ""}`}>
            <p className="text-[20px] font-medium tabular-nums tracking-[-0.03em]">{v}</p>
            <p className="text-[12px] text-[var(--fl-ink-3)]">{l}</p>
          </div>
        ))}
      </div>
      <ul className="divide-y divide-[var(--fl-line)]">
        {BOARD_ROWS.map((r) => (
          <li
            key={r.name}
            className="grid gap-x-4 gap-y-1.5 px-5 py-3 text-[13px] sm:grid-cols-[1fr_1fr_1.4fr_2fr] sm:items-center"
          >
            <span className="font-medium">{r.name}</span>
            <span className="tabular-nums text-[var(--fl-ink-2)]">
              in {r.inWk} · out {r.outWk}
            </span>
            <span
              className={`tabular-nums ${r.due.includes("overdue") ? "text-[var(--fl-warn-ink)]" : "text-[var(--fl-ink-2)]"}`}
            >
              {r.due}
            </span>
            <span className="flex flex-wrap gap-1.5">
              {r.flags.length === 0 ? (
                <span className="rounded border border-[var(--fl-line)] px-1.5 py-0.5 text-[11.5px] text-[var(--fl-accent-ink)]">
                  On track
                </span>
              ) : (
                r.flags.map(([label, sev]) => (
                  <span
                    key={label}
                    className={`rounded px-1.5 py-0.5 text-[11.5px] ${sev === "high" ? "bg-[var(--fl-warn-soft)] text-[var(--fl-warn-ink)]" : "border border-[var(--fl-line)] text-[var(--fl-ink-2)]"}`}
                  >
                    {label}
                  </span>
                ))
              )}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function LendersSection() {
  return (
    <section id="lenders" className="scroll-mt-16 border-t border-[var(--fl-line)]">
      <SectionHeader
        muted="Lenders see a household's finances once, at onboarding."
        strong="Fivo shows you every week."
        body="Borrowers who choose to share give their lender weekly money in and out, check-ins, dues and what they said on their calls — the household cash-flow picture RBI's repayment cap asks for, and the warning signs weeks before an EMI is missed."
        cta={
          <TryDemoButton lender className="fl-btn fl-btn-primary">
            See the lender board
            <span className="fl-chip">
              <Icon name="arrowRight" size={13} />
            </span>
          </TryDemoButton>
        }
      />
      <div className="fl-air-sand border-y border-[var(--fl-line)] px-4 py-12 md:px-10 md:py-16">
        <div className="fl-reveal mx-auto max-w-[60rem]">
          <BoardMock />
        </div>
      </div>
      <CellGrid
        items={[
          {
            icon: "alert",
            title: "EMI overdue, or “can't pay”",
            body: "Straight from the borrower's own words on their reminder call — with the reason, while there's still time to restructure.",
          },
          {
            icon: "chart",
            title: "EMIs above 50% of income",
            body: "Repayments against the income they actually logged, not a one-time declaration — RBI's microfinance cap, checked every week.",
          },
          {
            icon: "wave",
            title: "Income down, spending up",
            body: "Income 30% below their usual, or spending above income for two weeks — the quiet signs that come before a missed EMI.",
          },
          {
            icon: "history",
            title: "Gone quiet",
            body: "Three or more missed check-ins in a week. Engagement drops before repayments do.",
          },
          {
            icon: "users",
            title: "Riskiest first",
            body: "One board for the branch: who needs a visit this week, why, and what they said — sorted so officers start at the top.",
          },
          {
            icon: "clock",
            title: "About ₹100 a borrower a year",
            body: "A weekly one-minute call at enterprise voice-AI rates — a fraction of one avoided default on a ₹30,000 loan.",
          },
        ]}
      />
    </section>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Comparison table
 * ────────────────────────────────────────────────────────────────────── */
const COMPARE: Array<[string, string, string, string]> = [
  ["When you hear from the borrower", "After an EMI is missed", "Once, at onboarding", "Every evening, by choice"],
  ["What you learn", "A promise to pay", "Declared income", "Weekly money in and out, dues, reasons"],
  ["For the borrower", "Pressure", "Paperwork", "A free money habit"],
  ["Works on a basic phone", "Yes", "—", "Yes"],
  ["Regional languages", "Varies", "—", "Hindi, Marathi, Tamil, Telugu, Bengali"],
  ["Consent and control", "None", "One-time", "Opt-in, revocable any time"],
];

function Compare() {
  return (
    <section id="compare" className="scroll-mt-16 border-t border-[var(--fl-line)] pb-20 md:pb-28">
      <SectionHeader
        muted="Collections calls start after the default."
        strong="Fivo starts before."
        body="Voice AI in lending today mostly chases missed EMIs. Fivo is the call borrowers want to pick up — and that's what makes it an early warning."
      />
      <div className="fl-reveal mx-4 overflow-x-auto md:mx-10">
        <table className="w-full min-w-[44rem] border-collapse bg-[var(--fl-panel)] text-center text-[15px]">
          <thead>
            <tr>
              <th className="border border-[var(--fl-line)] px-4 py-4">
                <span className="sr-only">Compared on</span>
              </th>
              {["Collections calls", "Onboarding check", "Fivo"].map((h) => (
                <th
                  key={h}
                  className={`border border-[var(--fl-line)] px-4 py-4 text-[16px] font-medium ${h === "Fivo" ? "bg-[var(--fl-accent-soft)]" : ""}`}
                >
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {COMPARE.map(([label, collections, onboarding, fivo]) => (
              <tr key={label}>
                <th className="border border-[var(--fl-line)] px-4 py-4 font-medium">{label}</th>
                <td className="border border-[var(--fl-line)] px-4 py-4 text-[var(--fl-ink-2)]">{collections}</td>
                <td className="border border-[var(--fl-line)] px-4 py-4 text-[var(--fl-ink-2)]">{onboarding}</td>
                <td className="border border-[var(--fl-line)] bg-[var(--fl-accent-soft)]/50 px-4 py-4 font-medium">
                  {fivo}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Privacy
 * ────────────────────────────────────────────────────────────────────── */
function Privacy() {
  return (
    <section id="privacy" className="scroll-mt-16 border-t border-[var(--fl-line)]">
      <SectionHeader
        muted="The borrower's data, the borrower's call."
        strong="Built to respect the DPDPA."
        body="Sharing with a lender is the borrower's choice, in their app, and they can stop any time. Lenders see totals and flags — never what anyone bought."
        cta={
          <Link href="/privacy" className="fl-link">
            <span>Read the privacy policy</span>
            <Icon name="arrowRight" size={15} />
          </Link>
        }
      />
      <CellGrid
        items={[
          {
            icon: "shield",
            title: "Consent first, revocable",
            body: "A lender can only ask. The borrower accepts in Settings — and one tap stops sharing; the lender's view of them disappears.",
          },
          {
            icon: "lock",
            title: "Totals, never purchases",
            body: "Weekly money in and out, check-in days, dues and promises. Individual transactions stay with the borrower. Encrypted in transit and at rest.",
          },
          {
            icon: "erase",
            title: "Delete on request",
            body: "One-click data deletion from Settings, honoured within 7 days — including derived analytics and embedded vectors.",
          },
        ]}
      />
    </section>
  );
}

function Founder() {
  return (
    <section className="border-t border-[var(--fl-line)] px-4 py-20 md:px-10 md:py-28">
      <figure className="fl-reveal mx-auto max-w-[52rem]">
        <blockquote className="text-[clamp(1.5rem,2.8vw,2.25rem)] font-medium leading-[1.3] tracking-[-0.03em]">
          <span className="fl-mute">
            &ldquo;I built an expense tracker, then stopped using it &mdash; nothing ever reminded me.
            The people who need a nudge most, cash-heavy borrowers, have nothing calling them at
            all.
          </span>{" "}
          So now it calls.&rdquo;
        </blockquote>
        <figcaption className="mt-6 text-[14px] text-[var(--fl-ink-2)]">Fivo&rsquo;s founder</figcaption>
      </figure>
    </section>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Final CTA + footer
 * ────────────────────────────────────────────────────────────────────── */
function FinalCta() {
  return (
    <section className="fl-air-sage border-t border-[var(--fl-line)] px-4 py-24 text-center md:py-32">
      <div className="fl-reveal mx-auto max-w-[44rem]">
        <h2 className="fl-h2">
          <span className="fl-mute">Give borrowers a call worth picking up.</span> See trouble before
          it&rsquo;s a default.
        </h2>
        <p className="fl-lead mx-auto mt-5 max-w-[32rem]">
          Try both sides now — no signup. The call works on any phone; the app runs on Android and
          the web.
        </p>
        <div className="mt-9 flex flex-wrap justify-center gap-3">
          <TryDemoButton className="fl-btn fl-btn-primary">
            Try it as a borrower
            <span className="fl-chip">
              <Icon name="arrowRight" size={13} />
            </span>
          </TryDemoButton>
          <TryDemoButton lender className="fl-btn fl-btn-outline">
            See the lender board
          </TryDemoButton>
        </div>
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer className="border-t border-[var(--fl-line)]">
      <div className="mx-auto max-w-[77rem] px-4 pb-10 pt-14 md:px-10">
        <div className="mb-12 flex flex-wrap items-start justify-between gap-10">
          <div>
            <BrandMark />
            <p className="mt-4 max-w-[18rem] text-[14px] leading-relaxed text-[var(--fl-ink-2)]">
              The phone call that keeps borrowers on track — and gives their lenders an early
              warning.
            </p>
          </div>
          <div className="flex flex-wrap gap-x-8 gap-y-3 text-[14px] text-[var(--fl-ink-2)]">
            {[
              ["#calls", "The calls"],
              ["#borrowers", "Borrowers"],
              ["#lenders", "Lenders"],
              ["#compare", "Compare"],
              ["/privacy", "Privacy policy"],
              ["/login", "Sign in"],
              ["/signup", "Get started"],
            ].map(([href, label]) => (
              <Link key={href} href={href} className="transition-colors duration-300 hover:text-[var(--fl-ink)]">
                {label}
              </Link>
            ))}
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-4 border-t border-[var(--fl-line)] pt-6 text-[13px] text-[var(--fl-ink-3)]">
          <span>© {new Date().getFullYear()} Fivo. All rights reserved.</span>
          <span>Made for the moment after you spend.</span>
        </div>
      </div>
    </footer>
  );
}
