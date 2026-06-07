import Link from "next/link";

import { LandingFx } from "./_landing-fx";

/**
 * Marketing landing page. Lives at /, the dashboard moved to /app.
 *
 * Layout follows the design in `landing.html` (downloaded to ~/Downloads),
 * but uses our existing font stack (Plus Jakarta Sans for headlines via
 * `font-headline`) instead of the design's Fraunces serif. Theme tokens
 * (bg-background, text-primary, etc.) flow through so the page also
 * renders correctly under the light theme.
 *
 * Animations + a few mockup-specific styles (phone bezel glow, sound
 * wave keyframes, floating saved card) are scoped to this page in the
 * <style> block below — they aren't used anywhere else in the app.
 */
export const metadata = {
  title: "Fivo — Track expenses without typing",
  description:
    "Voice-first personal finance for India. Speak your expenses, set budgets, see insights — without ever opening a spreadsheet.",
};

export default function LandingPage() {
  return (
    <main className="relative min-h-screen overflow-x-hidden bg-background text-on-surface">
      <LandingStyles />
      <Header />
      <Hero />
      <Features />
      <HowItWorks />
      <Privacy />
      <FinalCta />
      <Footer />
      {/* Drives the scroll-reveal + sticky-nav-border behaviour. Mounted
          once at the bottom so the SSR shell paints instantly; the FX
          attach when the client takes over. */}
      <LandingFx />
    </main>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Header — sticky, blurred backdrop, faint border on scroll
 * ────────────────────────────────────────────────────────────────────── */
function Header() {
  return (
    <header
      data-landing-nav
      className="sticky top-0 z-50 bg-background/70 backdrop-blur-lg"
    >
      <div className="mx-auto flex h-[72px] max-w-[1140px] items-center justify-between px-7">
        <BrandMark />
        <div className="flex items-center gap-2">
          <a
            href="#features"
            className="hidden px-3 py-2 text-[15px] font-medium text-on-surface-variant transition-colors hover:text-on-surface sm:inline-block"
          >
            Features
          </a>
          <a
            href="#privacy"
            className="hidden px-3 py-2 text-[15px] font-medium text-on-surface-variant transition-colors hover:text-on-surface sm:inline-block"
          >
            Privacy
          </a>
          <Link
            href="/login"
            className="px-3 py-2 text-[15px] font-medium text-on-surface-variant transition-colors hover:text-on-surface"
          >
            Sign in
          </Link>
          <Link
            href="/signup"
            className="inline-flex items-center gap-2 rounded-full bg-primary px-4 py-2 text-sm font-semibold text-on-primary transition-all hover:-translate-y-[1px] hover:opacity-90"
          >
            Get started
          </Link>
        </div>
      </div>
    </header>
  );
}

function BrandMark({ size = 28 }: { size?: number }) {
  return (
    <Link href="/" className="inline-flex items-center gap-2.5" aria-label="Fivo home">
      <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
        <defs>
          <linearGradient id="bm-bg" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#1E3A33" />
            <stop offset="1" stopColor="#0C1311" />
          </linearGradient>
        </defs>
        <rect width="32" height="32" rx="7" fill="url(#bm-bg)" />
        <rect x="5.75"  y="11.3" width="3" height="9.4"   rx="1.5" fill="#86D5C1" />
        <rect x="10.13" y="8.8"  width="3" height="14.4"  rx="1.5" fill="#86D5C1" />
        <rect x="14.5"  y="6"    width="3" height="20"    rx="1.5" fill="#F2EFE4" />
        <rect x="18.88" y="8.2"  width="3" height="15.6"  rx="1.5" fill="#86D5C1" />
        <rect x="23.25" y="10.4" width="3" height="11.25" rx="1.5" fill="#86D5C1" />
      </svg>
      <span className="font-headline text-[21px] font-semibold tracking-tight lowercase">
        fivo
      </span>
    </Link>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Hero — copy on left, phone mockup on right
 * ────────────────────────────────────────────────────────────────────── */
function Hero() {
  return (
    <section id="top" className="relative pt-20 pb-24 md:pt-24 md:pb-28">
      {/* Two soft radial glows behind the hero — purely decorative */}
      <div className="pointer-events-none absolute -top-32 right-[-10%] size-[720px] rounded-full bg-[radial-gradient(circle,rgba(107,216,203,0.16)_0%,transparent_60%)]" />
      <div className="pointer-events-none absolute top-32 left-[-15%] size-[520px] rounded-full bg-[radial-gradient(circle,rgba(200,181,232,0.10)_0%,transparent_65%)]" />

      <div className="relative mx-auto max-w-[1140px] px-7">
        <div className="grid items-center gap-14 md:grid-cols-[1.05fr_0.95fr]">
          <div>
            <Eyebrow>
              <span className="block size-1.5 animate-[fivo-pulse_2s_infinite] rounded-full bg-primary" />
              Voice-first personal finance
            </Eyebrow>

            <h1 className="mt-7 font-headline text-[clamp(46px,6.5vw,78px)] font-medium leading-[1.02] tracking-[-2px]">
              Track expenses
              <br />
              without <em className="italic text-primary">typing.</em>
            </h1>

            <p className="mt-7 max-w-[480px] text-[18px] leading-[1.6] text-on-surface-variant">
              Hold the mic, say{" "}
              <strong className="font-semibold text-on-surface">
                &ldquo;200 on coffee&rdquo;
              </strong>
              , and Fivo logs it. Budgets, analytics, and an AI assistant —
              built in. No spreadsheets. No tapping fifteen times to add one
              transaction.
            </p>

            <div className="mt-9 flex flex-wrap items-center gap-3">
              <Link
                href="/signup"
                className="inline-flex items-center gap-2 rounded-full bg-primary px-[22px] py-[13px] text-[15px] font-semibold text-on-primary transition-all hover:-translate-y-[1px] hover:opacity-90"
              >
                Get on the closed beta
              </Link>
              <a
                href="#features"
                className="inline-flex items-center gap-2 rounded-full border border-outline-variant/40 bg-transparent px-[22px] py-[13px] text-[15px] font-semibold text-on-surface transition-colors hover:border-primary hover:bg-surface-container"
              >
                How it works ↓
              </a>
            </div>

            <p className="mt-6 flex items-center gap-2 text-[13px] text-on-surface-variant/70">
              <CheckIcon className="text-primary" />
              Closed beta live on Android · iOS coming soon
            </p>
          </div>

          <PhoneMockup />
        </div>
      </div>
    </section>
  );
}

function Eyebrow({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2 rounded-full border border-primary/20 bg-primary/10 px-3.5 py-1.5 text-[13px] font-semibold uppercase tracking-wider text-primary">
      {children}
    </span>
  );
}

function CheckIcon({ className = "" }: { className?: string }) {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden
    >
      <path d="M5 12l5 5L20 7" />
    </svg>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Phone mockup — pure CSS phone with voice-listening UI inside
 * Plus a floating "saved" card that breaks the bezel on the right side
 * ────────────────────────────────────────────────────────────────────── */
function PhoneMockup() {
  return (
    <div className="relative flex justify-center order-2 md:order-none">
      {/* Phone shell */}
      <div className="fivo-phone relative z-[2] h-[644px] w-[312px] overflow-hidden rounded-[46px] bg-background">
        {/* Dynamic Island */}
        <div className="absolute left-1/2 top-3 z-20 h-[30px] w-[104px] -translate-x-1/2 rounded-[18px] bg-black" />
        {/* Screen */}
        <div className="relative flex h-full flex-col px-[22px] pt-[54px] pb-6">
          <div className="mb-7 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-on-surface-variant">
            <span className="block size-[7px] animate-[fivo-pulse_1.6s_infinite] rounded-full bg-primary" />
            Listening
          </div>

          <p className="font-headline text-[26px] font-semibold leading-snug tracking-[-0.6px]">
            &ldquo;Two hundred on coffee at{" "}
            <span className="text-primary">Blue Tokai</span>&rdquo;
          </p>

          <div className="mt-auto flex flex-col items-center gap-4">
            {/* Sound wave */}
            <div className="flex h-14 items-center justify-center gap-1">
              {[0, 0.12, 0.24, 0.36, 0.18, 0.3, 0.06].map((delay, i) => (
                <span
                  key={i}
                  className="w-1 rounded-full bg-primary/85"
                  style={{
                    animation: `fivo-wave 1.1s ease-in-out infinite`,
                    animationDelay: `${delay}s`,
                  }}
                />
              ))}
            </div>

            {/* Mic button + animated ring */}
            <div className="relative flex size-[72px] items-center justify-center rounded-full bg-primary shadow-[0_8px_28px_rgba(107,216,203,0.35)]">
              <span className="pointer-events-none absolute -inset-2.5 animate-[fivo-ring_2s_ease-out_infinite] rounded-full border-[1.5px] border-primary/35" />
              <MicGlyph />
            </div>

            <p className="text-[11px] font-semibold uppercase tracking-wider text-on-surface-variant/70">
              Release to save
            </p>
          </div>
        </div>
      </div>

      {/* Floating "saved" card — sits outside the phone bezel */}
      <div className="fivo-saved-card absolute right-[-34px] top-32 z-[5] w-[248px] rounded-[18px] border border-outline-variant/20 bg-surface-container-high p-4 shadow-[0_24px_60px_rgba(0,0,0,0.5)] max-[560px]:right-[-8px] max-[560px]:w-[210px]">
        <div className="mb-3.5 flex items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[#B8DBA5]/15 px-2.5 py-1 text-[11px] font-semibold text-[#B8DBA5]">
            <svg
              width="11"
              height="11"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="3"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden
            >
              <path d="M20 6L9 17l-5-5" />
            </svg>
            Saved
          </span>
          <span className="ml-auto text-[11px] text-on-surface-variant/70">
            just now
          </span>
        </div>
        <div className="flex items-center gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-[#F3C970]/15 text-[#F3C970]">
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.7"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden
            >
              <path d="M3 11h18l-1 9a2 2 0 01-2 2H6a2 2 0 01-2-2l-1-9zM5 11V6a7 7 0 0114 0v5" />
            </svg>
          </div>
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold">Blue Tokai</p>
            <p className="mt-0.5 text-[11px] text-on-surface-variant">
              Food &amp; Drinks · Card
            </p>
          </div>
          <p className="ml-auto font-headline text-[20px] font-extrabold tabular-nums">
            −₹200
          </p>
        </div>
      </div>
    </div>
  );
}

function MicGlyph() {
  return (
    <svg width="26" height="26" viewBox="0 0 24 24" aria-hidden>
      <path
        d="M12 2a3 3 0 00-3 3v7a3 3 0 006 0V5a3 3 0 00-3-3z"
        className="fill-on-primary"
      />
      <path
        d="M19 11a7 7 0 01-14 0M12 18v3M8 21h8"
        fill="none"
        strokeWidth="2"
        strokeLinecap="round"
        className="stroke-on-primary"
      />
    </svg>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Features — 3 cards, each with a colored corner blob
 * ────────────────────────────────────────────────────────────────────── */
function Features() {
  return (
    <section id="features" className="py-24">
      <div className="mx-auto max-w-[1140px] px-7">
        <div data-reveal>
          <p className="mb-4 text-[13px] font-semibold uppercase tracking-wider text-primary">
            Less friction, more clarity
          </p>
          <h2 className="font-headline text-[clamp(32px,4.5vw,50px)] font-medium leading-[1.1] tracking-[-1.5px]">
            Designed for the moment
            <br />
            <em className="italic text-primary">after</em> you spend.
          </h2>
          <p className="mt-5 max-w-[540px] text-[17px] leading-relaxed text-on-surface-variant">
            Not three days later when you&rsquo;re squinting at a receipt
            trying to remember what it was for.
          </p>
        </div>

        <div className="mt-14 grid gap-5 md:grid-cols-3">
          <FeatureCard
            blob="rgba(107,216,203,0.18)"
            iconBg="bg-primary/15"
            iconColor="text-primary"
            title="Voice, text, or photo"
            body="Speak the transaction, type it, or snap a receipt. Fivo parses all three and pre-fills merchant, amount, and date — review and save in two taps."
            icon={
              <path d="M12 2a3 3 0 00-3 3v7a3 3 0 006 0V5a3 3 0 00-3-3zM19 11a7 7 0 01-14 0M12 18v3M8 21h8" />
            }
          />
          <FeatureCard
            blob="rgba(243,201,112,0.16)"
            iconBg="bg-[#F3C970]/15"
            iconColor="text-[#F3C970]"
            title="Budgets that warn you"
            body="Set a monthly cap per category and watch real-time progress on every screen. Get pinged before you overshoot — not after."
            icon={<path d="M3 17l6-6 4 4 8-8M14 7h7v7" />}
          />
          <FeatureCard
            blob="rgba(200,181,232,0.16)"
            iconBg="bg-[#C8B5E8]/15"
            iconColor="text-[#C8B5E8]"
            title="Assistant on tap"
            body={`Ask "How much on coffee this month?" or "Show last week’s transport." The AI hits your data and answers inline — no menu diving.`}
            icon={
              <path d="M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3z" />
            }
          />
        </div>
      </div>
    </section>
  );
}

function FeatureCard({
  blob,
  iconBg,
  iconColor,
  title,
  body,
  icon,
}: {
  blob: string;
  iconBg: string;
  iconColor: string;
  title: string;
  body: string;
  icon: React.ReactNode;
}) {
  return (
    <div
      data-reveal
      className="relative overflow-hidden rounded-3xl border border-outline-variant/20 bg-surface-container p-7 transition-all hover:-translate-y-1 hover:border-outline-variant/40"
    >
      <div
        className="pointer-events-none absolute -right-8 -top-8 size-28 rounded-full opacity-50"
        style={{ background: blob }}
      />
      <div
        className={`relative mb-5 flex size-[52px] items-center justify-center rounded-2xl ${iconBg} ${iconColor}`}
      >
        <svg
          width="24"
          height="24"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          {icon}
        </svg>
      </div>
      <h3 className="relative font-headline text-[23px] font-bold leading-snug tracking-tight">
        {title}
      </h3>
      <p className="relative mt-3 text-[15px] leading-relaxed text-on-surface-variant">
        {body}
      </p>
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * How it works — 3-step band with subtle gradient
 * ────────────────────────────────────────────────────────────────────── */
function HowItWorks() {
  return (
    <section className="border-y border-outline-variant/20 bg-gradient-to-b from-background to-surface-container-lowest py-24">
      <div className="mx-auto max-w-[1140px] px-7">
        <div data-reveal>
          <p className="mb-4 text-[13px] font-semibold uppercase tracking-wider text-primary">
            Three taps, not thirty
          </p>
          <h2 className="font-headline text-[clamp(32px,4.5vw,50px)] font-medium leading-[1.1] tracking-[-1.5px]">
            From spoken to <em className="italic text-primary">sorted.</em>
          </h2>
        </div>

        <div className="mt-14 grid gap-7 md:grid-cols-3">
          <Step
            num="01"
            title="Hold & speak"
            body="Tap the mic on any screen and say the spend naturally — amount, merchant, even the category."
          />
          <Step
            num="02"
            title="Fivo parses it"
            body="On-device transcription extracts the details and matches the merchant. You just glance and confirm."
          />
          <Step
            num="03"
            title="See it land"
            body="The transaction flows into budgets and analytics instantly — safe-to-spend updates the moment you save."
          />
        </div>
      </div>
    </section>
  );
}

function Step({
  num,
  title,
  body,
}: {
  num: string;
  title: string;
  body: string;
}) {
  return (
    <div
      data-reveal
      className="border-t-2 border-outline-variant/30 pt-6"
    >
      <p className="mb-3.5 font-headline text-[15px] font-semibold tracking-wider text-primary">
        {num}
      </p>
      <h4 className="mb-2 text-[19px] font-semibold tracking-tight">{title}</h4>
      <p className="text-[15px] leading-relaxed text-on-surface-variant">
        {body}
      </p>
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Privacy — two-column: pitch left, 3 stat cards right
 * ────────────────────────────────────────────────────────────────────── */
function Privacy() {
  return (
    <section id="privacy" className="py-24">
      <div className="mx-auto max-w-[1140px] px-7">
        <div className="grid items-start gap-16 md:grid-cols-[0.9fr_1.1fr]">
          <div data-reveal>
            <p className="mb-4 text-[13px] font-semibold uppercase tracking-wider text-primary">
              Your money, your data
            </p>
            <h2 className="font-headline text-[clamp(32px,4.5vw,50px)] font-medium leading-[1.1] tracking-[-1.5px]">
              Built to respect the{" "}
              <em className="italic text-primary">DPDPA.</em>
            </h2>
            <p className="mt-5 max-w-[540px] text-[17px] leading-relaxed text-on-surface-variant">
              Financial data is sensitive. Fivo is engineered around
              India&rsquo;s Digital Personal Data Protection Act from day one.
            </p>
            <div className="mt-6 inline-flex items-center gap-2 rounded-full border border-primary/20 bg-primary/10 px-3.5 py-2 text-[13px] font-semibold text-primary">
              <svg
                width="15"
                height="15"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden
              >
                <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
              </svg>
              DPDPA-aligned by design
            </div>
            <p className="mt-6 text-sm text-on-surface-variant">
              Read the full{" "}
              <Link href="/privacy" className="text-primary hover:underline">
                privacy policy
              </Link>
              .
            </p>
          </div>

          <div className="flex flex-col gap-3.5">
            <PrivacyCard
              title="Encrypted, end to end"
              body="Voice clips, receipt photos, and transactions are encrypted in transit (TLS) and at rest. Voice audio auto-expires from storage after 30 days."
              icon={<path d="M5 11h14v10H5V11zM8 11V7a4 4 0 118 0v4" />}
            />
            <PrivacyCard
              title="No third-party sharing"
              body="We never sell, share, or syndicate your financial data. Aggregated, anonymous analytics only — and only to improve the product."
              icon={<path d="M18 6L6 18M6 6l12 12" />}
            />
            <PrivacyCard
              title="Delete on request"
              body="One-click data deletion from Settings. Honored within 7 days — including derived analytics and embedded vectors."
              icon={
                <path d="M3 6h18M8 6V4h8v2M19 6l-1 14a2 2 0 01-2 2H8a2 2 0 01-2-2L5 6" />
              }
            />
          </div>
        </div>
      </div>
    </section>
  );
}

function PrivacyCard({
  title,
  body,
  icon,
}: {
  title: string;
  body: string;
  icon: React.ReactNode;
}) {
  return (
    <div
      data-reveal
      className="flex gap-4 rounded-[20px] border border-outline-variant/20 bg-surface-container p-5"
    >
      <div className="flex size-11 shrink-0 items-center justify-center rounded-[13px] bg-primary/15 text-primary">
        <svg
          width="22"
          height="22"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          {icon}
        </svg>
      </div>
      <div>
        <h4 className="mb-1.5 text-[17px] font-semibold tracking-tight">
          {title}
        </h4>
        <p className="text-sm leading-relaxed text-on-surface-variant">
          {body}
        </p>
      </div>
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Final CTA — big glowing box
 * ────────────────────────────────────────────────────────────────────── */
function FinalCta() {
  return (
    <section id="signup" className="py-24">
      <div className="mx-auto max-w-[1140px] px-7">
        <div
          data-reveal
          className="relative overflow-hidden rounded-[36px] border border-outline-variant/40 bg-gradient-to-br from-surface-container-high to-surface-container p-10 text-center md:p-20"
        >
          <div className="pointer-events-none absolute -bottom-44 left-1/2 size-[600px] h-[360px] -translate-x-1/2 rounded-full bg-[radial-gradient(circle,rgba(107,216,203,0.20),transparent_65%)]" />
          <h2 className="relative font-headline text-[clamp(34px,5vw,56px)] font-medium leading-[1.05] tracking-[-1.8px]">
            Stop typing
            <br />
            your finances.
          </h2>
          <p className="relative mt-4 text-[17px] text-on-surface-variant">
            Closed beta is live on Android. iOS coming soon.
          </p>
          <div className="relative mt-8 flex flex-wrap justify-center gap-3">
            <Link
              href="/signup"
              className="inline-flex items-center gap-2 rounded-full bg-primary px-[22px] py-[13px] text-[15px] font-semibold text-on-primary transition-all hover:-translate-y-[1px] hover:opacity-90"
            >
              Join the beta
            </Link>
            <Link
              href="/login"
              className="inline-flex items-center gap-2 rounded-full border border-outline-variant/40 bg-transparent px-[22px] py-[13px] text-[15px] font-semibold text-on-surface transition-colors hover:border-primary hover:bg-surface-container"
            >
              Sign in
            </Link>
          </div>
        </div>
      </div>
    </section>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Footer
 * ────────────────────────────────────────────────────────────────────── */
function Footer() {
  return (
    <footer className="border-t border-outline-variant/20 pt-14 pb-10">
      <div className="mx-auto max-w-[1140px] px-7">
        <div className="mb-10 flex flex-wrap items-start justify-between gap-8">
          <div>
            <BrandMark size={26} />
            <p className="mt-3.5 max-w-[280px] text-sm leading-relaxed text-on-surface-variant">
              Voice-first personal finance for India. Speak it, save it,
              understand it.
            </p>
          </div>
          <div className="flex flex-wrap gap-7 text-sm text-on-surface-variant">
            <a href="#features" className="transition-colors hover:text-on-surface">
              Features
            </a>
            <a href="#privacy" className="transition-colors hover:text-on-surface">
              Privacy
            </a>
            <Link href="/privacy" className="transition-colors hover:text-on-surface">
              Policy
            </Link>
            <Link href="/login" className="transition-colors hover:text-on-surface">
              Sign in
            </Link>
            <Link href="/signup" className="transition-colors hover:text-on-surface">
              Get started
            </Link>
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-4 text-[13px] text-on-surface-variant/70">
          <span>© {new Date().getFullYear()} Fivo. All rights reserved.</span>
          <span>Made for the moment after you spend.</span>
        </div>
      </div>
    </footer>
  );
}

/* ──────────────────────────────────────────────────────────────────────
 * Scoped keyframes for the landing-only animations. Inlining them here
 * keeps the rest of the app's globals.css clean — these are not reused
 * anywhere else.
 * ────────────────────────────────────────────────────────────────────── */
function LandingStyles() {
  return (
    <style
      dangerouslySetInnerHTML={{
        __html: `
        @keyframes fivo-pulse {
          0%, 100% { opacity: 1; transform: scale(1); }
          50%      { opacity: 0.4; transform: scale(1.5); }
        }
        @keyframes fivo-wave {
          0%, 100% { height: 10px; }
          50%      { height: 42px; }
        }
        @keyframes fivo-ring {
          0%   { transform: scale(0.85); opacity: 0.8; }
          100% { transform: scale(1.35); opacity: 0; }
        }
        @keyframes fivo-float {
          0%, 100% { transform: translateY(0); }
          50%      { transform: translateY(-10px); }
        }
        .fivo-saved-card { animation: fivo-float 5s ease-in-out infinite; }
        .fivo-phone {
          box-shadow:
            0 40px 90px rgba(0, 0, 0, 0.55),
            0 0 0 9px #0a0a0a,
            0 0 0 10px rgba(255, 255, 255, 0.07);
        }
      `,
      }}
    />
  );
}
