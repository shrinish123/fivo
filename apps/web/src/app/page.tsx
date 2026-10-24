import Link from "next/link";

import { TryDemoButton } from "@/components/try-demo-button";

import { LandingFx } from "./_landing-fx";
import { Icon, type IconName } from "./_landing-icons";
import { BrandMark, LandingNav } from "./_landing-nav";
import "./landing.css";

/**
 * Marketing landing page. Lives at /, the dashboard lives at /app.
 *
 * Clean SaaS layout: Manrope throughout, an off-white page framed by
 * hairline rules, two-tone headings, split feature rows (copy left,
 * product mock on a soft gradient right) and a comparison table.
 * Styles live in landing.css, scoped under `.fl`.
 */
export const metadata = {
  title: "Fivo — the finance app that calls you",
  description:
    "Every evening Fivo rings for a minute. Say what you spent — in English or Hinglish — and it's logged, read back, and saved. Budgets, insights and an AI assistant included.",
};

export default function LandingPage() {
  return (
    <main className="fl min-h-[100dvh] overflow-x-clip">
      <AnnouncementBar />
      <LandingNav />
      {/* Hairline frame down the content column, like a ruled sheet. */}
      <div className="mx-auto max-w-[77rem] border-x border-[var(--fl-line)]">
        <Hero />
        <Stats />
        <CallSection />
        <MoreFeatures />
        <Founder />
        <Compare />
        <Privacy />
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
      <Link href="/signup" className="inline-flex items-center gap-2 hover:opacity-80">
        <span className="border-b border-white/60">
          New: Fivo now calls you every evening to log the day&rsquo;s spends
        </span>
        <Icon name="arrowRight" size={14} />
      </Link>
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
          <h1 className="fl-h1">The finance app that calls you</h1>
          <div className="mt-9 flex flex-wrap gap-3">
            <TryDemoButton className="fl-btn fl-btn-primary">
              Try it now, no signup
              <span className="fl-chip">
                <Icon name="arrowRight" size={13} />
              </span>
            </TryDemoButton>
            <Link href="/signup" className="fl-btn fl-btn-outline">
              Get started free
            </Link>
            <TryDemoButton lender className="fl-btn fl-btn-outline">
              Lenders: see the early-warning board
            </TryDemoButton>
          </div>
          <p className="mt-3 text-[13px] opacity-70">
            A sample week of spends and calls. Talk to Fivo right in your browser.
          </p>
        </div>
        <p className="fl-lead md:pt-3">
          Expense trackers fail for one reason: you forget to open them. Fivo
          rings you for a minute at the time you pick. Say &ldquo;auto 220,
          chai 30&rdquo;, hear it read back, say yes &mdash; and your day is
          logged.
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
  { who: "you", text: "Auto 220, chai 30… aur Swiggy 410." },
  { who: "fivo", text: "Auto two twenty, chai thirty, Swiggy four ten. Save these?" },
  { who: "you", text: "Haan, save karo." },
  { who: "fivo", text: "Saved! ₹660 today. Heads-up: food budget is at 82%." },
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
          <span className="inline-flex items-center gap-1 rounded-full bg-[var(--fl-accent-soft)] px-2 py-0.5 text-[11.5px] font-medium text-[var(--fl-accent)]">
            <Icon name="check" size={12} />3 saved
          </span>
        </div>
        <ul className="divide-y divide-[var(--fl-line)] px-5">
          {[
            ["Auto", "Transport", 220],
            ["Chai", "Food & Dining", 30],
            ["Swiggy", "Food & Dining", 410],
          ].map(([m, c, a]) => (
            <li key={m} className="flex items-center gap-3 py-3">
              <div>
                <p className="text-[14px] font-medium">{m}</p>
                <p className="text-[12px] text-[var(--fl-ink-3)]">{c}</p>
              </div>
              <span className="ml-auto inline-flex items-center gap-1 rounded border border-[var(--fl-line)] px-1.5 py-0.5 text-[11px] text-[var(--fl-ink-2)]">
                <Icon name="phone" size={11} />
                Call
              </span>
              <span className="w-14 text-right text-[14px] font-medium tabular-nums">₹{a}</span>
            </li>
          ))}
        </ul>
        <div className="flex items-center justify-between border-t border-[var(--fl-line)] px-5 py-4 text-[13px]">
          <span className="text-[var(--fl-ink-2)]">Today</span>
          <span className="font-semibold tabular-nums">₹660</span>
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

function Stats() {
  const items = [
    ["~60s", "per call"],
    ["EN · हिंदी", "English, Hindi or Hinglish"],
    ["0", "expenses saved without your yes"],
    ["1", "call a day, at your time"],
  ];
  return (
    <section className="grid grid-cols-2 md:grid-cols-4">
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
 * The call — tabs + split feature rows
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
    title: "A one-minute call at the time you pick",
    body: "Add your number, choose a language and a time. Fivo rings once a day and opens with the only question that matters.",
    link: { label: "Set up your call", href: "/signup" },
    points: [
      "English, Hindi or Hinglish — switch mid-call",
      "One scheduled call a day, plus “Call me now”",
      "Say “that’s all” and it wraps up",
    ],
    air: "fl-air-sky",
    mock: <SettingsMock />,
  },
  {
    id: "readback",
    icon: "check",
    label: "Read-back",
    title: "Nothing saves until you say yes",
    body: "Every expense is drafted first and read back to you. Correct anything out loud before it touches your ledger.",
    link: { label: "See a call", href: "#top" },
    points: [
      "Fix one out loud: “chai was 50”",
      "“Log it” or “haan” counts as a yes",
      "Never guesses an amount — it asks",
    ],
    air: "fl-air-sage",
    mock: <ReadbackMock />,
  },
  {
    id: "history",
    icon: "history",
    label: "Call history",
    title: "Every call, on the record",
    body: "Each call gets its own page in the app: the recording, the transcript, and exactly what it saved.",
    link: { label: "Open the dashboard", href: "/login" },
    points: [
      "Replay the recording",
      "Read the transcript line by line",
      "A Call badge on every expense it saved",
    ],
    air: "fl-air-sand",
    mock: <HistoryMock />,
  },
  {
    id: "budgets",
    icon: "bell",
    label: "Budgets",
    title: "A heads-up before you overshoot",
    body: "Set a cap per category. When one gets close, the evening call tells you — while there’s still month left to fix it.",
    link: { label: "Start budgeting", href: "/signup" },
    points: [
      "Category caps with live progress",
      "Budget alerts spoken on the call",
      "Ask “how much this month?” anytime",
    ],
    air: "fl-air-dusk",
    mock: <BudgetMock />,
  },
];

function CallSection() {
  return (
    <section id="call" className="scroll-mt-16">
      <SectionHeader
        muted="Logging fails when you have to remember."
        strong="So Fivo remembers for you."
        body="No app to open and no streak to keep. Once a day, Fivo calls, you talk for a minute, and your spending is up to date."
        cta={
          <Link href="/signup" className="fl-btn fl-btn-primary">
            Get your first call
            <span className="fl-chip">
              <Icon name="arrowRight" size={13} />
            </span>
          </Link>
        }
      />

      <div
        id="features"
        className="grid scroll-mt-16 grid-cols-2 border-y border-[var(--fl-line)] bg-[var(--fl-panel)] md:grid-cols-4"
      >
        {CALL_ROWS.map((r, i) => (
          <a
            key={r.id}
            href={`#${r.id}`}
            className={`border-[var(--fl-line)] px-3 py-3.5 text-center text-[15px] transition-colors duration-300 hover:bg-[var(--fl-bg)] ${i % 2 === 0 ? "border-r" : ""} ${i === 1 ? "md:border-r" : ""} ${i < 2 ? "border-b md:border-b-0" : ""}`}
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

function MockField({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-[10.5px] uppercase tracking-[0.08em] text-[var(--fl-ink-3)]">{label}</p>
      <p className="mt-1 rounded-md border border-[var(--fl-line)] px-3 py-2 text-[13px] tabular-nums">
        {value}
      </p>
    </div>
  );
}

function SettingsMock() {
  return (
    <div className="fl-mock p-5">
      <p className="text-[15px] font-medium">Daily check-in call</p>
      <p className="mt-1 text-[12.5px] text-[var(--fl-ink-2)]">Nothing is saved until you say yes.</p>
      <div className="mt-4 grid grid-cols-2 gap-3">
        <MockField label="Phone" value="+91 98765 43210" />
        <MockField label="Language" value="Hindi / Hinglish" />
        <MockField label="Call time" value="21:00" />
        <div>
          <p className="text-[10.5px] uppercase tracking-[0.08em] text-[var(--fl-ink-3)]">Every day</p>
          <span className="mt-2 inline-flex h-6 w-10 items-center rounded-full bg-[var(--fl-accent)] p-0.5">
            <span className="ml-auto size-5 rounded-full bg-white" />
          </span>
        </div>
      </div>
      <div className="mt-5 flex gap-2">
        <span className="rounded-md border border-[var(--fl-line)] px-3 py-1.5 text-[12.5px]">
          Call me now
        </span>
        <span className="rounded-md bg-[var(--fl-ink)] px-3 py-1.5 text-[12.5px] text-[var(--fl-on-ink)]">Save</span>
      </div>
    </div>
  );
}

function ReadbackMock() {
  return (
    <div className="fl-mock p-5">
      <div className="space-y-2.5">
        <p className="w-fit max-w-[85%] rounded-xl bg-[var(--fl-bg)] px-3.5 py-2 text-[13.5px]">
          Chai 30 and Swiggy 410. Save these?
        </p>
        <p className="ml-auto w-fit max-w-[85%] rounded-xl bg-[var(--fl-ink)] px-3.5 py-2 text-[13.5px] text-[var(--fl-on-ink)]">
          Chai was 50 actually.
        </p>
        <p className="w-fit max-w-[85%] rounded-xl bg-[var(--fl-bg)] px-3.5 py-2 text-[13.5px]">
          Got it — chai 50, Swiggy 410. Save?
        </p>
        <p className="ml-auto w-fit rounded-xl bg-[var(--fl-ink)] px-3.5 py-2 text-[13.5px] text-[var(--fl-on-ink)]">
          Log it.
        </p>
      </div>
      <div className="mt-4 flex items-center gap-2 rounded-lg bg-[var(--fl-accent-soft)] px-3 py-2 text-[12.5px] text-[var(--fl-accent)]">
        <Icon name="check" size={14} />
        Saved 2 · ₹460
      </div>
    </div>
  );
}

function HistoryMock() {
  return (
    <div className="fl-mock overflow-hidden">
      <div className="flex items-center justify-between border-b border-[var(--fl-line)] px-5 py-3.5">
        <p className="text-[14px] font-medium">Tue, 21 Oct · 9:01 pm</p>
        <span className="text-[11.5px] text-[var(--fl-ink-3)]">Completed · 43s</span>
      </div>
      <div className="px-5 py-4">
        <div className="flex items-center gap-3 rounded-lg border border-[var(--fl-line)] px-3 py-2">
          <span className="flex size-7 items-center justify-center rounded-full bg-[var(--fl-ink)] text-[var(--fl-on-ink)]">
            <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden>
              <path d="M2 1l7 4-7 4z" fill="currentColor" />
            </svg>
          </span>
          <span className="h-1 flex-1 rounded-full bg-[var(--fl-line)]">
            <span className="block h-1 w-2/5 rounded-full bg-[var(--fl-ink)]" />
          </span>
          <span className="text-[11.5px] tabular-nums text-[var(--fl-ink-3)]">0:17</span>
        </div>
        <p className="mt-4 text-[10.5px] uppercase tracking-[0.08em] text-[var(--fl-ink-3)]">Transcript</p>
        <div className="mt-2 space-y-1.5 text-[13px]">
          <p>
            <span className="text-[var(--fl-ink-3)]">Fivo · </span>What did you spend on today?
          </p>
          <p>
            <span className="text-[var(--fl-ink-3)]">You · </span>Metro 64 and ice cream 100.
          </p>
        </div>
      </div>
      <div className="flex items-center justify-between border-t border-[var(--fl-line)] px-5 py-3 text-[13px]">
        <span className="text-[var(--fl-ink-2)]">Saved on this call</span>
        <span className="font-medium tabular-nums">2 · ₹164</span>
      </div>
    </div>
  );
}

function BudgetMock() {
  const rows: Array<[string, number, string]> = [
    ["Food & Dining", 82, "₹4,100 of ₹5,000"],
    ["Transport", 54, "₹1,620 of ₹3,000"],
    ["Shopping", 23, "₹690 of ₹3,000"],
  ];
  return (
    <div className="fl-mock p-5">
      <p className="text-[15px] font-medium">October budgets</p>
      <ul className="mt-4 space-y-4">
        {rows.map(([name, pct, detail]) => (
          <li key={name}>
            <div className="flex items-baseline justify-between text-[13px]">
              <span className="font-medium">{name}</span>
              <span className="text-[var(--fl-ink-3)]">{detail}</span>
            </div>
            <span className="mt-2 block h-1.5 rounded-full bg-[var(--fl-bg)]">
              <span
                className={`block h-1.5 rounded-full ${pct >= 80 ? "bg-[var(--fl-warn)]" : "bg-[var(--fl-ink)]"}`}
                style={{ width: `${pct}%` }}
              />
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-5 flex items-center gap-2 rounded-lg bg-[var(--fl-warn-soft)] px-3 py-2 text-[12.5px] text-[var(--fl-warn-ink)]">
        <Icon name="bell" size={14} />
        On tonight&rsquo;s call: food is at 82%.
      </p>
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Bordered three-cell grid (rest of the app, privacy)
 * ────────────────────────────────────────────────────────────────────── */
function CellGrid({ items }: { items: Array<{ icon: IconName; title: string; body: string }> }) {
  return (
    <div className="grid border-t border-[var(--fl-line)] bg-[var(--fl-panel)] md:grid-cols-3">
      {items.map((it, i) => (
        <div
          key={it.title}
          className={`fl-reveal border-[var(--fl-line)] px-4 py-10 md:px-10 md:py-12 ${i < items.length - 1 ? "border-b md:border-b-0 md:border-r" : ""}`}
        >
          <Icon name={it.icon} size={22} />
          <h3 className="mt-6 text-[19px] font-medium tracking-[-0.02em]">{it.title}</h3>
          <p className="mt-2.5 text-[15.5px] leading-relaxed text-[var(--fl-ink-2)]">{it.body}</p>
        </div>
      ))}
    </div>
  );
}

function MoreFeatures() {
  return (
    <section>
      <SectionHeader
        muted="And when you do open the app,"
        strong="it's all there."
        body="The call keeps your ledger honest. The app turns it into something you can act on."
      />
      <CellGrid
        items={[
          {
            icon: "mic",
            title: "Voice, text or photo",
            body: "Hold the mic and say it, type it, or snap a receipt. Fivo pre-fills merchant, amount and date.",
          },
          {
            icon: "sparkle",
            title: "Ask about your money",
            body: "“How much on food this month?” The assistant answers from your own data, in the app or on the call.",
          },
          {
            icon: "chart",
            title: "Analytics that add up",
            body: "Monthly trends, category breakdowns and recurring bills — all fed by the calls you already take.",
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
 * Comparison table
 * ────────────────────────────────────────────────────────────────────── */
const COMPARE: Array<[string, string, string, string]> = [
  ["Who remembers to log", "You", "You", "Fivo calls you"],
  ["Effort per day", "Tapping through forms", "Typing into cells", "About a minute of talking"],
  ["Hands-free", "No", "No", "Yes"],
  ["Hinglish", "Rarely", "No", "Yes"],
  ["Checks before saving", "No", "No", "Reads every item back"],
  ["Record of what you said", "No", "No", "Recording + transcript"],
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
                <span className="sr-only">Feature</span>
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
        body="Financial data is sensitive. Fivo is engineered around India's Digital Personal Data Protection Act from day one."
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
            title: "Encrypted, end to end",
            body: "Voice clips, receipt photos, and transactions are encrypted in transit (TLS) and at rest. Voice audio auto-expires from storage after 30 days.",
          },
          {
            icon: "shield",
            title: "No third-party sharing",
            body: "We never sell, share, or syndicate your financial data. Aggregated, anonymous analytics only — and only to improve the product.",
          },
          {
            icon: "erase",
            title: "Delete on request",
            body: "One-click data deletion from Settings. Honored within 7 days — including derived analytics and embedded vectors.",
          },
        ]}
      />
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
          Closed beta is live on Android, iOS coming soon. The call works on any phone.
        </p>
        <div className="mt-9 flex flex-wrap justify-center gap-3">
          <TryDemoButton className="fl-btn fl-btn-primary">
            Try it now, no signup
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
              Voice-first personal finance for India. It calls, you talk, your money makes sense.
            </p>
          </div>
          <div className="flex flex-wrap gap-x-8 gap-y-3 text-[14px] text-[var(--fl-ink-2)]">
            {[
              ["#call", "The call"],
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
