import Link from "next/link";

import { TryDemoButton } from "@/components/try-demo-button";

import { LandingFx } from "./_landing-fx";
import { Icon, type IconName } from "./_landing-icons";
import { BrandMark, LandingNav } from "./_landing-nav";
import "./landing.css";

/**
 * Marketing landing page. Lives at /, the dashboard lives at /app.
 *
 * Personal finance, told from one idea: money diaries fail when you have to
 * remember, so Fivo calls. The calls first, then what the app adds, then
 * why it works, privacy and the founder's note.
 *
 * Clean SaaS layout: Manrope throughout, an off-white page framed by
 * hairline rules, two-tone headings, split feature rows (copy left,
 * product mock on a soft gradient right) and a comparison table.
 * Styles live in landing.css, scoped under `.fl`.
 */
export const metadata = {
  title: "Fivo — the finance app that calls you",
  description:
    "Every evening Fivo rings for a minute, in English, Hindi, Marathi, Tamil, Telugu or Bengali. Say what you spent, hear it read back, say yes. A money habit that keeps itself.",
};

export default function LandingPage() {
  return (
    <main className="fl min-h-[100dvh] overflow-x-clip">
      <LandingNav />
      {/* Hairline frame down the content column, like a ruled sheet. */}
      <div className="mx-auto max-w-[77rem] border-x border-[var(--fl-line)]">
        <Hero />
        <Stats />
        <CallsSection />
        <FeaturesSection />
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

/* ──────────────────────────────────────────────────────────────────────
 * Hero
 * ────────────────────────────────────────────────────────────────────── */
function Hero() {
  return (
    <section id="top">
      <div className="grid gap-8 px-4 pb-14 pt-16 md:grid-cols-[1.25fr_1fr] md:gap-16 md:px-10 md:pb-16 md:pt-24">
        <div>
          <h1 className="fl-h1">The finance app that calls you</h1>
          <div className="mt-9 flex flex-wrap gap-3">
            <TryDemoButton className="fl-btn fl-btn-primary">
              Try it now
              <span className="fl-chip">
                <Icon name="arrowRight" size={13} />
              </span>
            </TryDemoButton>
            <Link href="/signup" className="fl-btn fl-btn-outline">
              Get started free
            </Link>
          </div>
          <p className="mt-3 text-[13px] opacity-70">
            No signup. A sample week of spending and calls, yours for 24 hours.
          </p>
        </div>
        <p className="fl-lead md:pt-3">
          Every evening Fivo rings for a minute, in English, Hindi, Marathi, Tamil, Telugu or
          Bengali. Say what you spent, hear it read back, and say yes. No app to open, no forms
          &mdash; just a money habit that keeps itself.
        </p>
      </div>

      <div className="fl-air-sage relative overflow-hidden border-y border-[var(--fl-line)] px-4 pt-12 md:px-10 md:pt-16">
        <HeroCall />
      </div>
    </section>
  );
}

const HERO_TURNS: Array<{ who: "fivo" | "you"; text: string }> = [
  { who: "fivo", text: "Hi Aarav, Fivo here! What did you spend on today?" },
  { who: "you", text: "Lunch 180, Uber 240. Oh, and Netflix renewed, 649." },
  { who: "fivo", text: "Lunch 180, Uber 240 and Netflix 649. Save these?" },
  { who: "you", text: "Yes." },
  { who: "fivo", text: "Saved! Your ₹4,200 card bill is due Friday — want a reminder?" },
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
            <p className="text-[12px] text-[var(--fl-ink-3)]">On call · 0:38</p>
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
              ["Lunch", "Food", "−₹180"],
              ["Uber", "Transport", "−₹240"],
              ["Netflix", "Subscriptions", "−₹649"],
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
              <span className="w-16 text-right text-[14px] font-medium tabular-nums">{a}</span>
            </li>
          ))}
        </ul>
        <div className="flex items-center justify-between border-t border-[var(--fl-line)] px-5 py-4 text-[13px]">
          <span className="text-[var(--fl-ink-2)]">Card bill</span>
          <span className="font-semibold tabular-nums">₹4,200 · Friday</span>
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

/* What a call asks of you, in four numbers. */
function Stats() {
  const items = [
    ["~60s", "per call, at the time you pick"],
    ["6", "languages, and you can switch mid-call"],
    ["0", "expenses saved without your yes"],
    ["0", "forms to fill in"],
  ];
  return (
    <section aria-label="At a glance" className="grid grid-cols-2 md:grid-cols-4">
      {items.map(([v, l], i) => (
        <div
          key={l}
          className={`border-b border-[var(--fl-line)] px-4 py-8 md:px-10 ${i % 2 === 0 ? "border-r" : ""} ${i === 1 ? "md:border-r" : ""} ${i === 3 ? "md:border-r-0" : ""}`}
        >
          <p className="text-[clamp(1.6rem,2.6vw,2.2rem)] font-medium tracking-[-0.04em]">{v}</p>
          <p className="mt-1 text-[14px] text-[var(--fl-ink-2)]">{l}</p>
        </div>
      ))}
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
    title: "One minute, at the time you pick",
    body: "Fivo opens with the only question that matters, takes everything you spent in one breath, reads it back, and saves on a yes.",
    link: { label: "Try a check-in", href: "/talk" },
    points: [
      "English, Hindi, Marathi, Tamil, Telugu or Bengali",
      "Nothing saves until you say yes",
      "Correct it out loud: “lunch was 200”",
    ],
    air: "fl-air-sky",
    mock: <ReadbackMock />,
  },
  {
    id: "review",
    icon: "target",
    label: "Weekly review",
    title: "A look back, and one goal for the week",
    body: "On the day you choose, Fivo recaps the last seven days against the seven before, asks one question, and agrees a spending goal it follows up on every evening.",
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
    label: "Bill reminder",
    title: "A heads-up before a bill is due",
    body: "The day before an EMI or card bill is due, a short call: already paid, will pay, or part of it. Say “paid it” and Fivo marks it done.",
    link: { label: "Try a reminder", href: "/talk?kind=reminder" },
    points: [
      "Loans, EMIs and credit cards, with their due dates",
      "“Paid it” marks it paid by voice",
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
        body="No app to open, no forms. Three short calls — one every evening, one each week, one before a bill is due — keep your money logged and your bills on time."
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
        <Bubble who="fivo">What did you spend on today?</Bubble>
        <Bubble who="you">Chai 20, groceries 640, and metro 45.</Bubble>
        <Bubble who="fivo">Chai 20, groceries 640, metro 45. Save these?</Bubble>
        <Bubble who="you">Haan.</Bubble>
      </div>
      <div className="mt-4 flex items-center gap-2 rounded-lg bg-[var(--fl-accent-soft)] px-3 py-2 text-[12.5px] text-[var(--fl-accent-ink)]">
        <Icon name="check" size={14} />
        Saved 3 · ₹705 today
      </div>
    </div>
  );
}

function ReviewMock() {
  return (
    <div className="fl-mock p-5">
      <p className="text-[12px] uppercase tracking-[0.08em] text-[var(--fl-ink-3)]">Sunday review</p>
      <div className="mt-3 space-y-2.5">
        <Bubble who="fivo">Your week: ₹6,850, up ₹900 on last week. Eating out was the biggest. How did it feel?</Bubble>
        <Bubble who="you">Too many food deliveries.</Bubble>
        <Bubble who="fivo">Food under ₹2,000 this week?</Bubble>
        <Bubble who="you">Okay.</Bubble>
      </div>
      <div className="mt-4 rounded-lg border border-[var(--fl-line)] px-3 py-2.5">
        <div className="flex items-baseline justify-between text-[13px]">
          <span className="font-medium">Food under ₹2,000</span>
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
      <p className="text-[12px] uppercase tracking-[0.08em] text-[var(--fl-ink-3)]">Bill reminder · 24s</p>
      <div className="mt-3 space-y-2.5">
        <Bubble who="fivo">Quick reminder — your ₹4,200 credit card bill is due tomorrow. Will you pay it in full?</Bubble>
        <Bubble who="you">Paid it this morning.</Bubble>
        <Bubble who="fivo">Nice — marked paid. Your next one is the car EMI on the 5th.</Bubble>
      </div>
      <p className="mt-4 flex items-center gap-2 rounded-lg bg-[var(--fl-accent-soft)] px-3 py-2 text-[12.5px] text-[var(--fl-accent-ink)]">
        <Icon name="check" size={14} />
        Card bill marked paid
      </p>
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Bordered cell grids (features, privacy)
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

function FeaturesSection() {
  return (
    <section id="features" className="scroll-mt-16">
      <SectionHeader
        muted="And when you do open the app,"
        strong="it's all there."
        body="The calls keep your ledger honest. The app turns it into something you can act on. Every call is opt-in: you pick the days, the time, and what Fivo brings up."
        cta={
          <TryDemoButton className="fl-btn fl-btn-primary">
            Try it now
            <span className="fl-chip">
              <Icon name="arrowRight" size={13} />
            </span>
          </TryDemoButton>
        }
      />
      <CellGrid
        items={[
          {
            icon: "mic",
            title: "Voice, text or a photo",
            body: "Hold the mic and say it, type it, or upload a bill or statement. Fivo fills in merchant, amount and date, and checks with you first.",
          },
          {
            icon: "sparkle",
            title: "Ask about your money",
            body: "“How much did I spend on food this month?” The assistant answers from your own data, and can add, edit or budget for you once you say yes.",
          },
          {
            icon: "chart",
            title: "Budgets that speak up",
            body: "Set a cap by voice — “make food 3,000” — and when a category passes 80%, the evening call tells you before you overshoot.",
          },
          {
            icon: "bank",
            title: "Loans, EMIs and cards",
            body: "Every EMI and card bill with its due date, on Home and on your calls. Mark paid in the app, or just say “paid it”.",
          },
          {
            icon: "flame",
            title: "A streak worth keeping",
            body: "Days in a row with the day logged. Missed a call? Fivo rings once more, and the next call catches up on yesterday.",
          },
          {
            icon: "translate",
            title: "In your language",
            body: "English, Hindi, Marathi, Tamil, Telugu or Bengali. Start in one and switch mid-call just by speaking another — Hinglish is fine.",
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
  ["Who remembers to log", "You", "You", "Fivo calls you"],
  ["Effort per day", "Tapping through forms", "Typing into cells", "About a minute of talking"],
  ["Hands-free", "No", "No", "Yes"],
  ["Indian languages", "Rarely", "No", "Six, and Hinglish"],
  ["Checks before saving", "No", "No", "Reads every item back"],
  ["Reminds you of bills", "Sometimes", "No", "A call the day before"],
];

function Compare() {
  return (
    <section id="compare" className="scroll-mt-16 border-t border-[var(--fl-line)] pb-20 md:pb-28">
      <SectionHeader
        muted="Why a phone call works"
        strong="when apps don't."
        body="Most expense apps and spreadsheets assume you'll show up every day. Fivo assumes you won't — and shows up for you."
      />
      <div className="fl-reveal mx-4 overflow-x-auto md:mx-10">
        <table className="w-full min-w-[40rem] border-collapse bg-[var(--fl-panel)] text-center text-[15px]">
          <thead>
            <tr>
              <th className="border border-[var(--fl-line)] px-4 py-4">
                <span className="sr-only">Compared on</span>
              </th>
              {["Typical expense app", "Spreadsheet", "Fivo"].map((h) => (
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
            {COMPARE.map(([label, app, sheet, fivo]) => (
              <tr key={label}>
                <th className="border border-[var(--fl-line)] px-4 py-4 font-medium">{label}</th>
                <td className="border border-[var(--fl-line)] px-4 py-4 text-[var(--fl-ink-2)]">{app}</td>
                <td className="border border-[var(--fl-line)] px-4 py-4 text-[var(--fl-ink-2)]">{sheet}</td>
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
        muted="Your money, your data."
        strong="Built to respect the DPDPA."
        body="Financial data is sensitive. Fivo is built around India's Digital Personal Data Protection Act from day one."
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
            icon: "lock",
            title: "Encrypted in transit and at rest",
            body: "Voice clips, receipt photos and transactions are encrypted in transit (TLS) and at rest.",
          },
          {
            icon: "shield",
            title: "No third-party sharing",
            body: "We never sell or share your financial data. Aggregated, anonymous analytics only — and only to improve the product.",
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
            &ldquo;I built an expense tracker, then stopped using it. Not because it was bad &mdash;
          </span>{" "}
          because nothing ever reminded me. So now it calls.&rdquo;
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
          <span className="fl-mute">Add your number, pick a time.</span> Pick up tonight.
        </h2>
        <p className="fl-lead mx-auto mt-5 max-w-[32rem]">
          Try it now with no signup. The call works on any phone; the app runs on Android and the
          web.
        </p>
        <div className="mt-9 flex flex-wrap justify-center gap-3">
          <TryDemoButton className="fl-btn fl-btn-primary">
            Try it now
            <span className="fl-chip">
              <Icon name="arrowRight" size={13} />
            </span>
          </TryDemoButton>
          <Link href="/signup" className="fl-btn fl-btn-outline">
            Get started free
          </Link>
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
              The finance app that calls you. It rings, you talk, your money makes sense.
            </p>
          </div>
          <div className="flex flex-wrap gap-x-8 gap-y-3 text-[14px] text-[var(--fl-ink-2)]">
            {[
              ["#calls", "The calls"],
              ["#features", "Features"],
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
